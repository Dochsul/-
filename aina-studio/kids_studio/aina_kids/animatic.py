"""Animatic renderer: episode script -> MP4 with character voices, subtitles and timeline.

This is the standard first production pass in animation (timing + voices + staging).
Each scene uses, if present, a generated visual from `visuals_dir/<scene_id>.png`
(module 2 output); otherwise a calm storyboard card in the series palette.
Runs on CPU. Output is checked by safety.check_video().
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import textwrap
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from aina_voice import audio
from aina_voice.pipeline import WORK_SR

from .bible import Episode, Series
from .formats import RESOLUTIONS, get_format
from . import visuals
from .voices import CharacterVoices

LEAD_IN, LINE_GAP, TAIL = 0.6, 0.45, 0.8
FPS = 25

FONT_CANDIDATES = [
    os.environ.get("AINA_FONT", ""),
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
    "C:/Windows/Fonts/arial.ttf",
]


def _font(size: int) -> ImageFont.ImageFont:
    for f in FONT_CANDIDATES:
        if f and Path(f).exists():
            return ImageFont.truetype(f, size)
    return ImageFont.load_default(size)


def _rgb(hexv: str) -> tuple[int, int, int]:
    return tuple(int(hexv[i:i + 2], 16) for i in (1, 3, 5))


@dataclass
class Cue:
    start: float
    end: float
    scene_id: str
    speaker: str | None
    text: str


@dataclass
class Timeline:
    duration_s: float = 0.0
    scenes: list[dict] = field(default_factory=list)
    cues: list[Cue] = field(default_factory=list)
    draft_voices: list[str] = field(default_factory=list)
    song_placeholders: list[str] = field(default_factory=list)
    songs: list[dict] = field(default_factory=list)  # real sung songs (Music Studio)
    animated_scenes: list[str] = field(default_factory=list)  # scenes made of generated video shots


def _card(series: Series, ep: Episode, scene_idx: int, size, speaker: str | None, subtitle: str,
          visual: Path | None) -> Image.Image:
    w, h = size
    sc = ep.scenes[scene_idx]
    pal = series.style.palette or ["#FAF4EE", "#E6D9E7", "#254C40"]
    bg = _rgb(pal[scene_idx % min(len(pal), 2)])  # alternate between the two lightest-listed colours
    img = Image.new("RGB", size, bg)
    if visual and visual.exists():
        art = Image.open(visual).convert("RGB")
        art = art.resize((w, int(art.height * w / art.width))) if art.width / art.height < w / h else \
            art.resize((int(art.width * h / art.height), h))
        img.paste(art, ((w - art.width) // 2, (h - art.height) // 2))
    d = ImageDraw.Draw(img)
    ink = _rgb(pal[2] if len(pal) > 2 else "#333333")
    title_font, small, sub_font = _font(int(h * 0.045)), _font(int(h * 0.028)), _font(int(h * 0.042))
    d.text((int(w * 0.05), int(h * 0.05)), series.title.get(ep.language, series.id), font=title_font, fill=ink)
    d.text((int(w * 0.05), int(h * 0.05) + int(h * 0.06)),
           f"{ep.number}. {ep.title} · {sc.setting}"[:90], font=small, fill=ink)

    if not (visual and visual.exists()):
        cast = sc.characters
        n = max(len(cast), 1)
        r = int(min(w / (n * 3.2), h * 0.14))
        cy = int(h * 0.5)
        for i, cid in enumerate(cast):
            c = series.character(cid)
            cx = int(w * (i + 1) / (n + 1))
            rr = int(r * 1.12) if cid == speaker else r
            col = _rgb(c.colors[0]) if c.colors else (200, 200, 200)
            outline = _rgb(pal[-1]) if cid == speaker else ink
            d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), fill=col, outline=outline, width=max(4, rr // 12))
            name = c.name.get(ep.language, cid)
            tw = d.textlength(name, font=small)
            d.text((cx - tw / 2, cy + rr + int(h * 0.015)), name, font=small, fill=ink)
        act = textwrap.fill(sc.action, width=70 if w > h else 38)
        d.multiline_text((int(w * 0.05), int(h * 0.72)), act, font=small, fill=ink, spacing=6)

    if subtitle:
        width_chars = 48 if w > h else 26
        lines = textwrap.wrap(subtitle, width=width_chars)[:3]
        lh = int(h * 0.055)
        box_h = lh * len(lines) + int(h * 0.03)
        y0 = int(h * 0.97) - box_h
        d.rounded_rectangle((int(w * 0.04), y0, int(w * 0.96), y0 + box_h), radius=int(h * 0.02),
                            fill=(255, 255, 255), outline=ink, width=2)
        for i, ln in enumerate(lines):
            tw = d.textlength(ln, font=sub_font)
            d.text(((w - tw) / 2, y0 + int(h * 0.015) + i * lh), ln, font=sub_font, fill=ink)
    return img


def _spread_lines(lyrics: str, start: float, end: float) -> list[tuple[str, tuple[float, float]]]:
    """Subtitle timing for a sung song: lyric lines spread over the vocal part (intro/outro trimmed)."""
    lines = [x.strip() for x in lyrics.splitlines() if x.strip() and not x.strip().startswith("[")]
    if not lines:
        return []
    a, b = start + 0.12 * (end - start), end - 0.08 * (end - start)
    step = (b - a) / len(lines)
    return [(ln, (a + i * step, a + (i + 1) * step)) for i, ln in enumerate(lines)]


def _srt_time(t: float) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def render(series: Series, ep: Episode, studio, out_dir: Path, visuals_dir: Path | None = None,
           allow_draft: bool = True, sing=None) -> tuple[Path, Timeline]:
    """sing(scene_id, lyrics, language) -> (wav, sr, meta): a real sung song (songs.make_singer).
    Without it, lyrics are spoken and the scene is listed in Timeline.song_placeholders."""
    out_dir.mkdir(parents=True, exist_ok=True)
    fmt = get_format(ep.format)
    size = RESOLUTIONS[fmt.aspect]
    voices = CharacterVoices(series, studio, allow_draft=allow_draft)
    frames_dir = out_dir / "frames"
    shutil.rmtree(frames_dir, ignore_errors=True)
    frames_dir.mkdir()

    tl = Timeline()
    track: list[np.ndarray] = []
    concat_lines: list[str] = []
    t = 0.0
    frame_no = 0

    scene_lines: dict[int, list[str]] = {}

    def add_card(dur: float, idx: int, speaker, text):
        nonlocal frame_no
        scene_lines.setdefault(idx, []).append(f"file '{frames_dir / f'{frame_no:05d}.png'}'\nduration {dur:.3f}")
        visual = (visuals_dir / f"{ep.scenes[idx].id}.png") if visuals_dir else None
        p = frames_dir / f"{frame_no:05d}.png"
        _card(series, ep, idx, size, speaker, text, visual).save(p)
        concat_lines.append(f"file '{p.name}'\nduration {dur:.3f}")
        frame_no += 1

    for idx, sc in enumerate(ep.scenes):
        scene_start = t
        items = [(ln.character, ln.text) for ln in sc.lines]
        sung = None
        if sc.song:
            singer = sc.characters[0] if sc.characters else items[0][0]
            if sing is not None:
                swav, ssr, smeta = sing(sc.id, sc.song, ep.language)
                sung = (singer, audio.resample(swav, ssr, WORK_SR))
                tl.songs.append({"scene": sc.id, "model": smeta.get("model"), "qc": smeta.get("qc"),
                                 "file": smeta["files"]["wav"], "generation_seconds": smeta.get("generation_seconds")})
            else:
                items.append((singer, sc.song))
                tl.song_placeholders.append(sc.id)  # spoken placeholder: Music Studio not installed
        add_card(LEAD_IN, idx, None, "")
        track.append(audio.silence(LEAD_IN, WORK_SR))
        t += LEAD_IN
        for cid, text in items:
            wav, sr, _engine = voices.say(cid, text, ep.language)
            dur = len(wav) / sr
            add_card(dur + LINE_GAP, idx, cid, text)
            track += [wav, audio.silence(LINE_GAP, WORK_SR)]
            tl.cues.append(Cue(round(t, 3), round(t + dur, 3), sc.id, cid, text))
            t += dur + LINE_GAP
        if sung is not None:
            cid, wav = sung
            dur = len(wav) / WORK_SR
            add_card(dur + LINE_GAP, idx, cid, "♪ " + " / ".join(x.strip() for x in sc.song.splitlines()
                                                                 if x.strip() and not x.strip().startswith("[")))
            track += [wav, audio.silence(LINE_GAP, WORK_SR)]
            for line_txt, (a, b) in _spread_lines(sc.song, t, t + dur):
                tl.cues.append(Cue(round(a, 3), round(b, 3), sc.id, cid, "♪ " + line_txt))
            t += dur + LINE_GAP
        rest = max(sc.duration_s - (t - scene_start), TAIL)
        add_card(rest, idx, None, "")
        track.append(audio.silence(rest, WORK_SR))
        t += rest
        tl.scenes.append({"id": sc.id, "start": round(scene_start, 3), "end": round(t, 3),
                          "planned_s": sc.duration_s, "actual_s": round(t - scene_start, 3)})
    tl.duration_s = round(t, 3)
    tl.draft_voices = sorted(voices.drafts)

    # concat demuxer needs the last file repeated
    concat_lines.append(concat_lines[-1].split("\n")[0])
    (frames_dir / "list.txt").write_text("\n".join(concat_lines), encoding="utf-8")
    wav_path = out_dir / "dialogue.wav"
    audio.write(wav_path, audio.concat(track, WORK_SR), WORK_SR)
    srt = out_dir / "subtitles.srt"
    srt.write_text("\n".join(f"{i + 1}\n{_srt_time(c.start)} --> {_srt_time(c.end)}\n{c.text}\n"
                             for i, c in enumerate(tl.cues)), encoding="utf-8")

    clips = {sc.id: visuals.scene_clips(visuals_dir, sc.id) for sc in ep.scenes}
    video_in = frames_dir / "list.txt"
    if any(clips.values()):
        # animated episode: each scene becomes a segment (its generated shots, or its cards), then joined
        video_in = _scene_segments(ep, tl, clips, scene_lines, size, frames_dir)
        tl.animated_scenes = [sid for sid, c in clips.items() if c]
    mp4 = out_dir / ("episode.mp4" if any(clips.values()) else "animatic.mp4")
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(video_in),
           "-i", str(wav_path), "-i", str(srt),
           "-map", "0:v", "-map", "1:a", "-map", "2:s",
           "-vf", f"fps={FPS},format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
           *([] if any(clips.values()) else ["-tune", "stillimage"]),
           "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
           "-c:s", "mov_text", "-metadata:s:s:0", f"language={_iso3(ep.language)}",
           "-t", f"{tl.duration_s:.3f}", "-movflags", "+faststart", str(mp4)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {proc.stderr[-800:]}")
    shutil.rmtree(frames_dir, ignore_errors=True)
    (out_dir / "timeline.json").write_text(json.dumps(asdict(tl), ensure_ascii=False, indent=2), encoding="utf-8")
    return mp4, tl


def _probe_duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return float(out)


def _scene_segments(ep: Episode, tl: Timeline, clips: dict, scene_lines: dict, size, work: Path) -> Path:
    """One H.264 segment per scene with the exact scene duration from the timeline.
    Generated shots are joined and fitted: slowed down (to at least 0.6x speed) when a little shorter
    than the scene, trimmed when longer. When the shots are much shorter than the scene (a long song),
    they are cycled at 0.8x speed rather than freezing the last frame, so the picture keeps moving."""
    w, h = size
    fit = (f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},fps={FPS},"
           "format=yuv420p")
    segs = []
    for idx, sc in enumerate(ep.scenes):
        dur = next(x["actual_s"] for x in tl.scenes if x["id"] == sc.id)
        seg = work / f"seg_{idx:03d}.mp4"
        if clips[sc.id]:
            lst = work / f"clips_{idx:03d}.txt"
            lst.write_text("".join(f"file '{c.resolve()}'\n" for c in clips[sc.id]))
            raw = sum(_probe_duration(c) for c in clips[sc.id])
            speed, loop = _fit_speed(raw, dur)
            vf = f"setpts=PTS/{speed:.4f},{fit}" + ("" if loop else f",tpad=stop_mode=clone:stop_duration={dur:.3f}")
            cmd = ["ffmpeg", "-y", "-v", "error", *(["-stream_loop", "-1"] if loop else []),
                   "-f", "concat", "-safe", "0", "-i", str(lst), "-vf", vf]
        else:
            lst = work / f"cards_{idx:03d}.txt"
            lines = scene_lines[idx]
            lst.write_text("\n".join(lines + [lines[-1].split("\n")[0]]), encoding="utf-8")
            cmd = ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-vf", fit]
        subprocess.run([*cmd, "-t", f"{dur:.3f}", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                        str(seg)], check=True, capture_output=True)
        segs.append(seg)
    out = work / "segments.txt"
    out.write_text("".join(f"file '{p.resolve()}'\n" for p in segs))
    return out


def _fit_speed(raw: float, dur: float) -> tuple[float, bool]:
    """(speed, loop) to fill `dur` seconds from `raw` seconds of shots. Slow down to 0.6x at most;
    beyond that cycle the shots at 0.8x instead of holding a still frame."""
    if raw <= 0 or dur <= 0:
        return 1.0, False
    if raw / dur >= 0.6:
        return min(1.0, raw / dur), False
    return 0.8, True


def _iso3(lang: str) -> str:
    return {"ru": "rus", "en": "eng", "fr": "fra", "de": "deu", "es": "spa", "it": "ita"}.get(lang, "und")
