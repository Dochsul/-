"""AINA Director: one brief -> plan -> voice -> keyframes -> neural clips -> music -> edit -> QC -> MP4.

The plan is a plain JSON file (`plan.json`) in the project folder. In **manual** mode the director stops after
each stage so the owner (or an agent such as Claude) can review and edit plan.json or replace any produced
file; running again resumes from the first stage whose outputs are missing. In **auto** mode all stages run.

`draft_plan()` only splits the brief into scenes deterministically: it is a starting point, not a
screenwriter. Better scripts come from editing plan.json (by hand or by an LLM agent) before `run`.
Every stage records the model used and its wall time; nothing here calls a paid service.
"""

from __future__ import annotations

import os
import json
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

STAGES = ["voice", "keyframes", "clips", "music", "edit", "qc"]
SIZES = {"16:9": {"image": "16:9", "video": "16:9_draft", "final": (1920, 1080)},
         "9:16": {"image": "9:16", "video": "9:16_draft", "final": (1080, 1920)}}
STYLES = {
    "cinematic": "cinematic film still, anamorphic lens, shallow depth of field, soft volumetric light",
    "cgi": "soft 3D family CGI, rounded shapes, matte clay-like materials, warm soft daylight",
    "photo": "photorealistic, natural light, 35mm photography",
}
_X264 = os.environ.get("AINA_X264_PRESET", "medium")  # "veryfast" trades file size for ~3x faster edits
IMAGE_STYLE = {"cinematic": "cinematic", "cgi": "cgi_family", "photo": "photoreal"}


@dataclass
class Scene:
    id: str
    narration: str
    visual: str
    seconds: float = 4.0
    clip_seconds: float = 2.0       # neural video length per scene (CPU: ~4-5 min per second at 832x480);
                                    # 0 = no neural clip: a slow camera move over the keyframe (mixed mode)
    voice_s: float = 0.0            # filled by the voice stage


@dataclass
class Plan:
    title: str
    brief: str
    language: str = "ru"
    aspect: str = "16:9"
    style: str = "cinematic"
    voice_profile: str | None = None   # private profile id from Voice Studio (owner's consented clone or designed)
    music_mood: str = "inspiring"
    music_kind: str = "cinematic"
    grade: str = "warm_film"
    key_size: str | None = None        # Image Studio size for keyframes; None = full size, "draft_16:9" is ~3x faster
    still_key_size: str | None = None  # size for keyframes of camera-move scenes (clip_seconds == 0), e.g. "mid_16:9"
    scenes: list[Scene] = field(default_factory=list)
    log: dict = field(default_factory=dict)

    def save(self, folder: Path) -> Path:
        folder.mkdir(parents=True, exist_ok=True)
        p = folder / "plan.json"
        p.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")
        return p

    @classmethod
    def load(cls, folder: Path) -> "Plan":
        d = json.loads((folder / "plan.json").read_text(encoding="utf-8"))
        d["scenes"] = [Scene(**s) for s in d.get("scenes", [])]
        return cls(**d)


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?…])\s+", text.strip())
    return [p.strip() for p in parts if len(p.strip()) > 1]


def draft_plan(brief: str, title: str = "", language: str = "ru", aspect: str = "16:9", style: str = "cinematic",
               max_scenes: int = 8, voice_profile: str | None = None) -> Plan:
    if aspect not in SIZES:
        raise ValueError(f"aspect must be one of {list(SIZES)}")
    if style not in STYLES:
        raise ValueError(f"style must be one of {list(STYLES)}")
    sents = _sentences(brief) or [brief.strip()]
    # merge into at most max_scenes groups of consecutive sentences
    n = min(max_scenes, len(sents))
    groups = [sents[i * len(sents) // n:(i + 1) * len(sents) // n] for i in range(n)]
    scenes = []
    for i, g in enumerate(groups):
        text = " ".join(g)
        words = len(text.split())
        scenes.append(Scene(id=f"s{i + 1}", narration=text, visual=text,
                            seconds=round(max(3.0, words / 2.3 + 0.8), 1)))
    return Plan(title=title or (sents[0][:60] if sents else "AINA"), brief=brief, language=language,
                aspect=aspect, style=style, voice_profile=voice_profile, scenes=scenes)


def fit_speed(raw: float, dur: float) -> tuple[float, bool]:
    """(speed, loop) for fitting a `raw`-second clip into `dur` seconds.

    Slowing below 0.6x looks unnatural, so a much shorter clip is looped (ping-pong) at 0.8x instead
    of being held on its last frame.
    """
    if raw <= 0 or dur <= 0:
        return 1.0, False
    if raw / dur >= 0.6:
        return min(1.0, raw / dur), False
    return 0.8, True


def _done(folder: Path, stage: str, plan: Plan) -> bool:
    f = folder
    if stage == "voice":
        return all((f / "voice" / f"{s.id}.wav").exists() for s in plan.scenes)
    if stage == "keyframes":
        return all((f / "keys" / f"{s.id}.png").exists() for s in plan.scenes)
    if stage == "clips":
        return all((f / "clips" / f"{s.id}.mp4").exists() for s in plan.scenes)
    if stage == "music":
        return (f / "music.wav").exists()
    if stage == "edit":
        return (f / "final.mp4").exists()
    if stage == "qc":
        return (f / "qc.json").exists()
    raise ValueError(stage)


class Director:
    """`studios` is a dict with optional keys voice, image, video, music (the studio objects); tests pass fakes."""

    def __init__(self, folder: str | Path, studios: dict | None = None):
        self.folder = Path(folder)
        self.studios = studios or {}

    def _studio(self, key: str):
        if key not in self.studios:
            if key == "voice":
                from aina_voice.config import load_settings
                from aina_voice.pipeline import Studio
                self.studios[key] = Studio(load_settings())
            elif key == "image":
                from aina_image.studio import ImageStudio
                self.studios[key] = ImageStudio()
            elif key == "video":
                from aina_video.studio import VideoStudio
                self.studios[key] = VideoStudio()
            elif key == "music":
                from aina_music.studio import MusicStudio
                self.studios[key] = MusicStudio()
        return self.studios[key]

    def status(self) -> dict:
        plan = Plan.load(self.folder)
        return {s: _done(self.folder, s, plan) for s in STAGES}

    def run(self, mode: str = "auto", until: str | None = None) -> dict:
        """mode=auto: every missing stage. mode=manual: only the next missing stage, then stop for review."""
        plan = Plan.load(self.folder)
        ran = []
        stop = STAGES.index(until) if until else len(STAGES) - 1
        for stage in STAGES[:stop + 1]:     # never go past `until`, even when it is already done
            if _done(self.folder, stage, plan):
                continue
            t0 = time.time()
            info = getattr(self, f"_{stage}")(plan) or {}
            plan.log[stage] = {**info, "wall_seconds": round(time.time() - t0, 1)}
            plan.save(self.folder)
            ran.append(stage)
            if mode == "manual" or stage == until:
                break
        return {"ran": ran, "status": {s: _done(self.folder, s, plan) for s in STAGES},
                "final": str(self.folder / "final.mp4") if (self.folder / "final.mp4").exists() else None}

    # ---------- stages ----------
    def _voice(self, plan: Plan) -> dict:
        from aina_voice import audio
        from aina_voice.engines.base import SynthParams
        from aina_voice.pipeline import VoiceSpec
        st = self._studio("voice")
        out = self.folder / "voice"
        out.mkdir(parents=True, exist_ok=True)
        engine = None
        for s in plan.scenes:
            dst = out / f"{s.id}.wav"
            if dst.exists():            # resume a long project scene by scene
                wav, sr = audio.read(dst)
            else:
                spec = VoiceSpec(profile_id=plan.voice_profile) if plan.voice_profile else VoiceSpec()
                wav, sr, engine = st.render_audio(s.narration, spec, SynthParams(language=plan.language))
                audio.write(dst, wav, sr)
            s.voice_s = round(len(wav) / sr, 2)
            s.seconds = max(s.seconds, round(s.voice_s + 0.6, 2))
            plan.save(self.folder)
        return {"engine": engine, "profile": plan.voice_profile}

    def _keyframes(self, plan: Plan) -> dict:
        import shutil
        st = self._studio("image")
        out = self.folder / "keys"
        out.mkdir(parents=True, exist_ok=True)
        for i, s in enumerate(plan.scenes):
            if (out / f"{s.id}.png").exists():
                continue
            size = (plan.still_key_size if s.clip_seconds <= 0 else None) or plan.key_size or SIZES[plan.aspect]["image"]
            r = st.generate(s.visual, style=IMAGE_STYLE[plan.style], size=size,
                            seed=1000 + i, name=f"key-{s.id}")
            shutil.copy(r["paths"][0], out / f"{s.id}.png")
        return {"model": getattr(st, "model", "FLUX.2 klein 4B")}

    def _camera_move(self, plan: Plan, i: int, s: Scene, dst: Path) -> None:
        """Mixed mode: a slow documentary-style camera move over the keyframe instead of a neural clip.
        The still is oversampled to 4x the final size so the move stays smooth (no zoompan jitter)."""
        from aina_cine import editor
        w, h = SIZES[plan.aspect]["final"]
        fps, n = 24, int((s.seconds + 1.0) * 24)
        z = "1.0+0.12*on/{n}".format(n=n)
        moves = [  # zoom in, zoom out, pan right, pan left, drift up
            (f"zoom='{z}'", "x='iw/2-(iw/zoom/2)'", "y='ih/2-(ih/zoom/2)'"),
            (f"zoom='1.12-0.12*on/{n}'", "x='iw/2-(iw/zoom/2)'", "y='ih/2-(ih/zoom/2)'"),
            ("zoom='1.10'", f"x='(iw-iw/zoom)*on/{n}'", "y='ih/2-(ih/zoom/2)'"),
            ("zoom='1.10'", f"x='(iw-iw/zoom)*(1-on/{n})'", "y='ih/2-(ih/zoom/2)'"),
            ("zoom='1.10'", "x='iw/2-(iw/zoom/2)'", f"y='(ih-ih/zoom)*(1-on/{n})'"),
        ]
        zz, xx, yy = moves[i % len(moves)]
        src = self.folder / "keys" / f"{s.id}.png"
        editor._run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vf",
                     f"scale={w * 2}:{h * 2}:flags=lanczos,zoompan={zz}:{xx}:{yy}:d={n}:s={w}x{h}:fps={fps},"
                     "format=yuv420p", "-frames:v", str(n), "-c:v", "libx264", "-preset", _X264, "-crf", "16", str(dst)])

    def _clip_prompts(self, plan: Plan) -> list[str]:
        return [f"{s.visual}. {STYLES[plan.style]}, smooth natural motion, gentle camera move" for s in plan.scenes]

    def encode_prompts(self, plan: Plan | None = None) -> Path | None:
        """Encode every clip prompt once with the video text encoder (UMT5, ~11 GB) and save them.

        Clips then load only the video transformer: on a 16 GB machine the two never sit in memory
        together, and the text encoder can even be deleted from disk before the clips are made.
        """
        plan = plan or Plan.load(self.folder)
        out = self.folder / "clips" / "prompts.pt"
        st = self._studio("video")
        if not out.exists() and hasattr(st, "encode"):
            out.parent.mkdir(parents=True, exist_ok=True)
            st.encode(self._clip_prompts(plan), out)
        return out if out.exists() else None

    def _clips(self, plan: Plan) -> dict:
        import shutil
        out = self.folder / "clips"
        out.mkdir(parents=True, exist_ok=True)
        prompts = self._clip_prompts(plan)
        neural = any(s.clip_seconds > 0 for s in plan.scenes)
        emb = self.encode_prompts(plan) if neural else None  # all camera moves: no video model needed
        for i, s in enumerate(plan.scenes):
            dst = out / f"{s.id}.mp4"
            if dst.exists():
                continue
            if s.clip_seconds <= 0:
                self._camera_move(plan, i, s, dst)
                continue
            extra = {"embeds": str(emb), "index": i} if emb else {}
            meta = self._studio("video").generate(prompt=prompts[i], image=str(self.folder / "keys" / f"{s.id}.png"),
                               size=SIZES[plan.aspect]["video"], seconds=s.clip_seconds, seed=2000 + i,
                               name=f"clip-{s.id}", **extra)
            shutil.copy(meta["file"], dst)
        return {"model": "FastWan2.2-TI2V-5B" if neural else "camera moves", "prompt_embeds": bool(emb)}

    def _music(self, plan: Plan) -> dict:
        import shutil
        from aina_music.presets import MusicRequest
        total = sum(s.seconds for s in plan.scenes) + 3
        meta = self._studio("music").generate(
            MusicRequest(kind=plan.music_kind, mood=plan.music_mood, duration=total, language=plan.language),
            title=f"{plan.title}-score")
        shutil.copy(meta["files"]["wav"], self.folder / "music.wav")
        return {"model": "ACE-Step 1.5"}

    def _edit(self, plan: Plan, size: tuple[int, int] | None = None, out: Path | None = None,
              cta: tuple[str, Path] | None = None) -> dict:
        """Cut the film. `size` and `out` give another format of the same film (e.g. a vertical Short);
        `cta` = (text, wav) adds a closing call to action over the last shot, spoken and subtitled."""
        import numpy as np
        from aina_cine import editor
        from aina_voice import audio
        w, h = size or SIZES[plan.aspect]["final"]
        out = out or self.folder / "final.mp4"
        work = self.folder / "edit"
        work.mkdir(parents=True, exist_ok=True)
        title_s, xf = 3.0, 0.5
        # (shot id, source clip, seconds, narration, voice wav)
        items = [(s.id, self.folder / "clips" / f"{s.id}.mp4", s.seconds, s.narration,
                  self.folder / "voice" / f"{s.id}.wav") for s in plan.scenes]
        if cta:
            text, wav = cta
            cw, csr = audio.read(wav)
            items.append(("cta", items[-1][1], round(len(cw) / csr + 1.2, 2), text, Path(wav)))
        shots = []
        for sid, src, seconds, _, _ in items:
            # A clip close to the scene length is slowed (down to 0.6x). A much shorter one is played
            # forward then backward in a loop, so the picture keeps moving instead of freezing on a still.
            raw = editor.duration(src)
            speed, loop = fit_speed(raw, seconds + xf)
            dst = work / f"{sid}.mp4"
            if loop:
                pp = work / f"{src.stem}_pingpong.mp4"
                if not pp.exists():
                    editor._run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-filter_complex",
                                 "[0:v]split[a][b];[b]reverse,trim=start_frame=1[r];[a][r]concat=n=2:v=1:a=0",
                                 "-an", "-c:v", "libx264", "-preset", _X264, "-crf", "16", "-pix_fmt", "yuv420p", str(pp)])
                cmd = ["ffmpeg", "-y", "-v", "error", "-stream_loop", "-1", "-i", str(pp), "-vf",
                       f"setpts=PTS/{speed:.4f}"]
            else:
                cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vf",
                       f"setpts=PTS/{speed:.4f},tpad=stop_mode=clone:stop_duration={seconds:.2f}"]
            editor._run(cmd + ["-t", f"{seconds + xf:.2f}", "-an", "-c:v", "libx264", "-preset", _X264, "-crf", "16",
                               "-pix_fmt", "yuv420p", str(dst)])
            shots.append(dst)
        # narration track aligned to scene starts (title first, then scenes with crossfades)
        sr = 48000
        starts, t = [], title_s - xf
        for it in items:
            starts.append(t)
            t += it[2]
        total = t + 1.0
        track = np.zeros(int(total * sr), dtype=np.float32)
        lines = []
        for it, st0 in zip(items, starts):
            wav, wsr = audio.read(it[4])
            wav = audio.resample(wav, wsr, sr)
            a = int((st0 + 0.3) * sr)
            track[a:a + len(wav)] += wav[: max(0, len(track) - a)]
            lines.append((st0 + 0.3, st0 + 0.3 + len(wav) / sr, it[3]))
        tag = "" if out.name == "final.mp4" else f"_{out.stem}"
        audio.write(work / f"voice{tag}.wav", track, sr)
        ass = editor.subtitles(editor.words_from_lines(lines), work / f"subs{tag}.ass", size=(w, h))
        title = editor.titles(plan.title, work / f"title{tag}.mp4", size=(w, h), seconds=title_s)
        music = self.folder / "music.wav"
        editor.assemble(shots, out, size=(w, h), xfade=xf, voice=work / f"voice{tag}.wav",
                        music=music if music.exists() else None, ass=ass, grade_preset=plan.grade, title=title,
                        total=total)
        if out == self.folder / "final.mp4":
            editor.cover(out, self.folder / "cover.png", title=plan.title)
        return {"upscaled_from": SIZES[plan.aspect]["video"], "size": [w, h],
                "note": "neural clips are generated at draft size and upscaled with Lanczos"}

    def export_short(self, out: str | Path, cta_text: str = "", cta_wav: str | Path | None = None,
                     size: tuple[int, int] = (1080, 1920)) -> Path:
        """Vertical copy of a finished film for YouTube Shorts / Reels / TikTok: the same shots cropped to
        9:16, subtitles re-laid for the tall frame, and an optional spoken call to action at the end."""
        plan = Plan.load(self.folder)
        out = Path(out)
        self._edit(plan, size=size, out=out, cta=(cta_text, Path(cta_wav)) if cta_wav else None)
        return out

    def _qc(self, plan: Plan) -> dict:
        from aina_cine import editor
        rep = editor.qc(self.folder / "final.mp4", expect_aspect=plan.aspect)
        (self.folder / "qc.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"ok": rep.get("ok"), "problems": rep.get("problems")}


def join_chapters(folders: list[str | Path], out: str | Path) -> Path:
    """Join the final.mp4 of several Director projects (chapters of one long film) without re-encoding.

    Every chapter comes out of the same edit stage (same size, fps and codecs), so the concat demuxer
    can copy the streams: a 40-minute film is joined in seconds and loses no quality.
    """
    import subprocess
    out = Path(out)
    files = [Path(f) / "final.mp4" for f in folders]
    missing = [str(f) for f in files if not f.exists()]
    if missing:
        raise FileNotFoundError(f"chapters without final.mp4: {missing}")
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{f.resolve()}'\n" for f in files), encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    "-movflags", "+faststart", str(out)], check=True)
    lst.unlink()
    return out
