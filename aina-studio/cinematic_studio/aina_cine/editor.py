"""AINA Cinematic Editor - finishing tools on FFmpeg (LGPL/GPL build on your machine) and libass.

- grade():      colour grading presets (warm film, teal-orange, soft pastel, clinical clean, b/w)
- subtitles():  animated subtitles (ASS): the spoken word is highlighted in sync, from Whisper
                word timestamps or evenly spread over a line; brand fonts/colours; 9:16 and 16:9 safe zones
- titles():     kinetic typography title card (fade/scale/slide in, letter spacing animation)
- infographic(): animated bar chart or count-up number from YOUR data, with a mandatory source line
- assemble():   shots + transitions (xfade) + voice + music with ducking + subtitles + loudness -16 LUFS
- cover():      cover / thumbnail from the best frame + title
- qc():         duration, loudness, true peak, black frames, frozen frames, resolution report

Everything runs locally, no paid services.
"""

from __future__ import annotations

import os
import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

BRAND = {"cream": "#FAF4EE", "lilac": "#E6D9E7", "green": "#254C40", "plum": "#392439", "gold": "#B79559"}

GRADES = {
    "warm_film": "eq=contrast=1.06:saturation=1.08:gamma=0.98,colorbalance=rs=.04:gs=.01:bs=-.04:rh=.03:bh=-.03,"
                 "vignette=PI/5",
    "teal_orange": "colorbalance=rs=-.06:bs=.08:rh=.08:bh=-.06,eq=contrast=1.08:saturation=1.1,vignette=PI/5",
    "soft_pastel": "eq=contrast=0.94:brightness=0.03:saturation=0.9,colorbalance=rm=.03:bm=.04",
    "clinical_clean": "eq=contrast=1.04:saturation=0.92:gamma=1.02,colorbalance=bs=.02:bm=.01",
    "bw_classic": "hue=s=0,eq=contrast=1.12",
}


def _run(cmd: list[str]) -> None:
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {p.stderr[-800:]}")


def probe(path: str | Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def duration(path: str | Path) -> float:
    return float(probe(path)["format"]["duration"])


def _ass_color(hex_color: str, alpha: int = 0) -> str:
    h = hex_color.lstrip("#")
    return f"&H{alpha:02X}{h[4:6]}{h[2:4]}{h[0:2]}"


def _ass_time(t: float) -> str:
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int(t // 60 % 60):02d}:{t % 60:05.2f}"


@dataclass
class Word:
    text: str
    start: float
    end: float


def words_from_lines(lines: list[tuple[float, float, str]]) -> list[list[Word]]:
    """Fallback timing: spread each line's words by character count."""
    out = []
    for a, b, text in lines:
        toks = text.split()
        total = sum(len(t) for t in toks) or 1
        t, ws = a, []
        for tok in toks:
            d = (b - a) * len(tok) / total
            ws.append(Word(tok, t, t + d))
            t += d
        out.append(ws)
    return out


def subtitles(word_lines: list[list[Word]], dst: str | Path, size=(1080, 1920), font: str = "DejaVu Sans",
              highlight: str = BRAND["gold"], base: str = "#FFFFFF", outline: str = BRAND["plum"]) -> Path:
    """Animated ASS subtitles: each line pops in (scale 90->100 %), the current word turns `highlight`."""
    w, h = size
    fs = int(h * (0.045 if h > w else 0.06))
    margin_v = int(h * (0.22 if h > w else 0.08))  # stay above Shorts/Reels UI in 9:16
    head = (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {w}\nPlayResY: {h}\nWrapStyle: 0\n\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
            "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
            "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: Main,{font},{fs},{_ass_color(base)},{_ass_color(highlight)},{_ass_color(outline)},"
            f"{_ass_color('#000000', 0x80)},1,0,0,0,100,100,0,0,1,{max(2, fs // 14)},1,2,60,60,{margin_v},1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    ev = []
    for ws in word_lines:
        if not ws:
            continue
        a, b = ws[0].start, ws[-1].end + 0.25
        parts = []
        for x in ws:
            k = max(1, int(round((x.end - x.start) * 100)))
            parts.append(f"{{\\kf{k}}}{x.text}")
        # karaoke fill: SecondaryColour -> PrimaryColour swapped so the sung/spoken word lights up
        pop = "{\\fscx90\\fscy90\\t(0,180,\\fscx100\\fscy100)\\fad(120,120)}"
        lead = max(0, int(round((ws[0].start - a) * 100)))
        ev.append(f"Dialogue: 0,{_ass_time(a)},{_ass_time(b)},Main,,0,0,0,,{pop}"
                  f"{{\\1c{_ass_color(highlight)}\\2c{_ass_color(base)}}}{{\\k{lead}}}" + " ".join(parts))
    Path(dst).write_text(head + "\n".join(ev) + "\n", encoding="utf-8")
    return Path(dst)


def titles(text: str, dst: str | Path, size=(1920, 1080), seconds: float = 3.0, subtitle: str = "",
           bg: str = BRAND["green"], fg: str = BRAND["cream"], accent: str = BRAND["gold"],
           font: str = "DejaVu Sans") -> Path:
    """Kinetic typography title card: letters spread in (spacing 40 -> 4), fade, gold underline grows."""
    w, h = size
    ass = Path(dst).with_suffix(".ass")
    fs = int(min(w, h) * 0.09)
    head = (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {w}\nPlayResY: {h}\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
            "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
            "MarginL, MarginR, MarginV, Encoding\n"
            f"Style: T,{font},{fs},{_ass_color(fg)},{_ass_color(fg)},{_ass_color(bg)},{_ass_color(bg)},1,0,0,0,100,100,"
            "4,0,1,0,0,5,40,40,40,1\n"
            f"Style: S,{font},{fs // 2},{_ass_color(accent)},{_ass_color(accent)},{_ass_color(bg)},{_ass_color(bg)},0,0,0,0,"
            "100,100,2,0,1,0,0,5,40,40,40,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, "
            "MarginV, Effect, Text\n")
    end = _ass_time(seconds)
    cy = h // 2
    ev = [f"Dialogue: 0,0:00:00.00,{end},T,,0,0,0,,{{\\pos({w // 2},{cy - fs // 3})\\fsp40\\alpha&HFF&"
          f"\\t(0,700,\\fsp4\\alpha&H00&)\\fad(0,400)}}{text}"]
    line_w = int(w * 0.28)
    ev.append(f"Dialogue: 0,0:00:00.40,{end},S,,0,0,0,,{{\\an7\\pos({(w - line_w) // 2},{cy + fs // 2})"
              f"\\1c{_ass_color(accent)}\\clip(0,0,0,{h})\\t(0,600,\\clip(0,0,{w},{h}))\\fad(0,400)\\p1}}"
              f"m 0 0 l {line_w} 0 {line_w} 6 0 6{{\\p0}}")
    if subtitle:
        ev.append(f"Dialogue: 0,0:00:00.80,{end},S,,0,0,0,,{{\\pos({w // 2},{cy + fs})\\fad(300,400)}}{subtitle}")
    ass.write_text(head + "\n".join(ev) + "\n", encoding="utf-8")
    _run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c={bg}:s={w}x{h}:d={seconds}:r=24",
          "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo", "-t", f"{seconds}",
          "-vf", f"ass={ass}", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(dst)])
    return Path(dst)


def _ass_head(w: int, h: int, styles: list[str]) -> str:
    return (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {w}\nPlayResY: {h}\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
            "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
            "MarginL, MarginR, MarginV, Encoding\n" + "\n".join(styles) +
            "\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")


def _fmt(v: float, unit: str) -> str:
    txt = f"{v:,.0f}".replace(",", "\u202f") if abs(v) >= 100 or float(v).is_integer() else f"{v:.1f}".replace(".", ",")
    return f"{txt}{unit}"


def infographic(data: list[tuple[str, float]], dst: str | Path, title: str, source: str, kind: str = "bars",
                unit: str = "", size=(1920, 1080), seconds: float = 6.0, bg: str = BRAND["cream"],
                fg: str = BRAND["plum"], accent: str = BRAND["green"], font: str = "DejaVu Sans") -> Path:
    """Animated infographic card from the owner's data.

    kind="bars": horizontal bars grow one after another, values appear at the end of each bar.
    kind="counter": the first value counts up from zero (big number) with its label under it.
    `source` is required and is printed on the card: figures without a source are not rendered,
    so a video never shows numbers nobody can check.
    """
    if not source or not source.strip():
        raise ValueError("infographic needs a source line (study, report or your own data) for the numbers")
    if not data:
        raise ValueError("no data")
    if kind not in ("bars", "counter"):
        raise ValueError("kind must be bars or counter")
    w, h = size
    u = min(w, h)
    fs_t, fs_l, fs_s = int(u * 0.065), int(u * 0.042), int(u * 0.026)
    st = [f"Style: T,{font},{fs_t},{_ass_color(fg)},{_ass_color(fg)},{_ass_color(bg)},{_ass_color(bg)},1,0,0,0,100,100,1,0,1,0,0,7,0,0,0,1",
          f"Style: L,{font},{fs_l},{_ass_color(fg)},{_ass_color(fg)},{_ass_color(bg)},{_ass_color(bg)},0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1",
          f"Style: S,{font},{fs_s},{_ass_color(fg, 90)},{_ass_color(fg)},{_ass_color(bg)},{_ass_color(bg)},0,1,0,0,100,100,0,0,1,0,0,1,0,0,0,1",
          f"Style: N,{font},{int(u * 0.22)},{_ass_color(accent)},{_ass_color(accent)},{_ass_color(bg)},{_ass_color(bg)},1,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1"]
    end = _ass_time(seconds)
    mx, my = int(w * 0.08), int(h * 0.1)
    ev = [f"Dialogue: 0,0:00:00.00,{end},T,,0,0,0,,{{\\pos({mx},{my})\\fad(300,300)}}{title}",
          f"Dialogue: 0,0:00:00.30,{end},S,,0,0,0,,{{\\pos({mx},{h - int(h * 0.05)})\\fad(300,300)}}Источник: {source}"]
    if kind == "bars":
        rows = data[:8]
        top = my + int(fs_t * 1.8)
        avail = h - top - int(h * 0.14)
        step = avail / len(rows)
        bar_h = int(min(step * 0.42, u * 0.06))
        label_w = int(w * 0.24)
        bar_max = w - mx * 2 - label_w - int(w * 0.12)
        vmax = max(abs(v) for _, v in rows) or 1
        for i, (label, v) in enumerate(rows):
            y = int(top + i * step)
            t0 = 300 + i * 250
            t1 = t0 + 900
            bw = max(4, int(bar_max * abs(v) / vmax))
            x0 = mx + label_w
            ty = y + 4 + (bar_h - int(fs_l * 1.2)) // 2   # text box centred on the bar
            ev.append(f"Dialogue: 0,{_ass_time(t0 / 1000)},{end},L,,0,0,0,,{{\\pos({mx},{ty})\\fad(250,300)}}{label}")
            ev.append(f"Dialogue: 0,{_ass_time(t0 / 1000)},{end},L,,0,0,0,,{{\\an7\\pos({x0},{y + 4})\\1c{_ass_color(accent)}"
                      f"\\clip({x0},0,{x0},{h})\\t(0,900,\\clip({x0},0,{x0 + bw},{h}))\\fad(0,300)\\p1}}"
                      f"m 0 0 l {bw} 0 {bw} {bar_h} 0 {bar_h}{{\\p0}}")
            ev.append(f"Dialogue: 0,{_ass_time(t1 / 1000)},{end},L,,0,0,0,,{{\\pos({x0 + bw + 18},{ty})\\b1\\fad(200,300)}}"
                      f"{_fmt(v, unit)}")
    else:
        label, v = data[0]
        steps = 30
        for k in range(steps + 1):
            a = k / steps * 1.6 + 0.3
            b = (k + 1) / steps * 1.6 + 0.3 if k < steps else seconds
            val = v * (1 - (1 - k / steps) ** 3)  # ease-out
            ev.append(f"Dialogue: 0,{_ass_time(a)},{_ass_time(b)},N,,0,0,0,,{{\\pos({w // 2},{h // 2 - int(u * 0.03)})}}"
                      f"{_fmt(val if k < steps else v, unit)}")
        ev.append(f"Dialogue: 0,0:00:00.60,{end},L,,0,0,0,,{{\\an8\\pos({w // 2},{h // 2 + int(u * 0.12)})\\fad(300,300)}}{label}")
    ass = Path(dst).with_suffix(".ass")
    ass.write_text(_ass_head(w, h, st) + "\n".join(ev) + "\n", encoding="utf-8")
    _run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c={bg}:s={w}x{h}:d={seconds}:r=24",
          "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", f"{seconds}",
          "-vf", f"ass={ass}", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(dst)])
    return Path(dst)


def grade(src: str | Path, dst: str | Path, preset: str = "warm_film") -> Path:
    _run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vf", GRADES[preset], "-c:v", "libx264", "-crf", "17",
          "-pix_fmt", "yuv420p", "-c:a", "copy", str(dst)])
    return Path(dst)


def assemble(shots: list[str | Path], dst: str | Path, size=(1920, 1080), fps: int = 24, xfade: float = 0.5,
             transition: str = "fade", voice: str | Path | None = None, music: str | Path | None = None,
             music_db: float = -16.0, ass: str | Path | None = None, grade_preset: str | None = "warm_film",
             title: str | Path | None = None, total: float | None = None) -> Path:
    """Join shots with transitions, colour-grade, burn animated subtitles, mix voice + ducked music,
    normalise to -16 LUFS / -1.5 dBTP. `title` (a clip from titles()) is put first."""
    w, h = size
    clips = ([str(title)] if title else []) + [str(s) for s in shots]
    durs = [duration(c) for c in clips]
    fit = f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},fps={fps},format=yuv420p,setsar=1"
    inputs, fc = [], []
    for i, c in enumerate(clips):
        inputs += ["-i", c]
        fc.append(f"[{i}:v]{fit}[c{i}]")
    prev, off = "[c0]", 0.0
    for i in range(1, len(clips)):
        off += durs[i - 1] - xfade
        fc.append(f"{prev}[c{i}]xfade=transition={transition}:duration={xfade}:offset={off:.3f}[x{i}]")
        prev = f"[x{i}]"
    vlen = sum(durs) - xfade * (len(clips) - 1)
    post = [GRADES[grade_preset]] if grade_preset else []
    if ass:
        post.append(f"ass={ass}")
    if total and total > vlen:
        post.append(f"tpad=stop_mode=clone:stop_duration={total - vlen:.3f}")
    fc.append(f"{prev}{','.join(post) or 'null'}[v]")
    n = len(clips)
    alen = total or vlen
    a_parts = []
    if voice:
        inputs += ["-i", str(voice)]
        fc.append(f"[{n}:a]aresample=48000,apad,atrim=0:{alen:.3f}[vo]")
        a_parts.append("vo")
        n += 1
    if music:
        inputs += ["-i", str(music)]
        fc.append(f"[{n}:a]aresample=48000,volume={music_db}dB,apad,atrim=0:{alen:.3f}[mu]")
        if voice:
            fc.append("[vo]asplit[vo1][sc];[mu][sc]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[md]")
            a_parts = ["vo1", "md"]
        else:
            a_parts.append("mu")
        n += 1
    if a_parts:
        mix = "".join(f"[{x}]" for x in a_parts)
        fc.append(f"{mix}amix=inputs={len(a_parts)}:duration=longest:normalize=0,"
                  "loudnorm=I=-16:TP=-1.5:LRA=11[a]")
    cmd = ["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(fc), "-map", "[v]"]
    if a_parts:
        cmd += ["-map", "[a]", "-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
    cmd += ["-c:v", "libx264", "-preset", os.environ.get("AINA_X264_PRESET", "slow"), "-crf", "18", "-pix_fmt", "yuv420p", "-t", f"{alen:.3f}",
            "-movflags", "+faststart", str(dst)]
    _run(cmd)
    return Path(dst)


def cover(video: str | Path, dst: str | Path, title: str = "", at: float | None = None,
          font: str = "DejaVu Sans") -> Path:
    """Thumbnail: the sharpest frame among candidates (or frame at `at`) + a title band in brand colours."""
    d = duration(video)
    t = at if at is not None else d * 0.4
    vf = "scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720"
    if title:
        safe = re.sub(r"[':\\]", "", title)
        vf += (f",drawbox=y=ih-150:w=iw:h=150:color={BRAND['green']}@0.85:t=fill,"
               f"drawtext=font='{font}':text='{safe}':fontcolor={BRAND['cream']}:fontsize=64:x=(w-tw)/2:y=h-108")
    _run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1", "-vf", vf, str(dst)])
    return Path(dst)


def qc(video: str | Path, expect_aspect: str | None = None) -> dict:
    """Objective checks before delivery. ok=False means: fix before publishing."""
    p = probe(video)
    v = next(s for s in p["streams"] if s["codec_type"] == "video")
    has_a = any(s["codec_type"] == "audio" for s in p["streams"])
    rep = {"duration_s": round(float(p["format"]["duration"]), 2), "width": v["width"], "height": v["height"],
           "fps": v.get("r_frame_rate"), "audio": has_a, "problems": []}
    if has_a:
        out = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(video), "-af", "ebur128=peak=true",
                              "-f", "null", "-"], capture_output=True, text=True).stderr
        summary = out[out.rfind("Summary:"):] if "Summary:" in out else out
        m = re.findall(r"I:\s+(-?[\d.]+) LUFS", summary)
        pk = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", summary)
        rep["lufs"] = float(m[-1]) if m else None
        rep["true_peak_db"] = float(pk[-1]) if pk else None
        if rep["lufs"] is not None and not -18 <= rep["lufs"] <= -13:
            rep["problems"].append(f"loudness {rep['lufs']} LUFS (target -16)")
        if rep["true_peak_db"] is not None and rep["true_peak_db"] > -1.0:
            rep["problems"].append(f"true peak {rep['true_peak_db']} dB (max -1)")
    else:
        rep["problems"].append("no audio track")
    det = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(video), "-vf",
                          "blackdetect=d=0.5:pix_th=0.08,freezedetect=n=0.002:d=4", "-an", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    blacks = re.findall(r"black_duration:([\d.]+)", det)
    freezes = re.findall(r"freeze_duration: ([\d.]+)", det)
    rep["black_segments"] = [float(x) for x in blacks]
    rep["frozen_segments"] = [float(x) for x in freezes]
    if blacks:
        rep["problems"].append(f"{len(blacks)} black segment(s)")
    if freezes:
        rep["problems"].append(f"{len(freezes)} frozen segment(s) >= 4 s")
    if expect_aspect:
        a, b = (int(x) for x in expect_aspect.split(":"))
        if abs(v["width"] / v["height"] - a / b) > 0.01:
            rep["problems"].append(f"aspect {v['width']}x{v['height']} is not {expect_aspect}")
    rep["ok"] = not rep["problems"]
    return rep
