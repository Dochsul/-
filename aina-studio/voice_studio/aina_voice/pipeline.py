"""High-level generation: long texts, dialogues, batches, audio enhancement.

text -> pronunciation dictionary -> pause markup -> sentence chunks -> engine
     -> join with pauses -> speed -> loudness normalisation -> WAV / MP3 -> history
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

from . import audio, text as textmod
from .config import Settings
from .engines import EngineUnavailable, SynthParams, default_engine, get_engine
from .history import History
from .profiles import ProfileStore

WORK_SR = 24000


@dataclass
class VoiceSpec:
    engine: str | None = None
    profile_id: str | None = None


@dataclass
class Result:
    id: str
    files: dict[str, str]
    seconds: float
    elapsed: float
    engine: str
    chunks: int


class Studio:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.profiles = ProfileStore(settings.profiles_dir)
        self.history = History(settings.db_path)

    # ---------- core ----------
    def _render(self, raw_text: str, voice: VoiceSpec, params: SynthParams):
        engine_id = default_engine(voice.engine or self.settings.default_engine)
        engine = get_engine(engine_id)
        reference = ref_text = cache = None
        if voice.profile_id:
            prof = self.profiles.get(voice.profile_id)
            if not engine.info.voice_cloning:
                raise EngineUnavailable(f"Engine '{engine_id}' cannot clone voices; choose chatterbox or qwen3 "
                                        f"for profile '{prof.name}'.")
            reference = prof.reference_path(self.settings.profiles_dir)
            ref_text = prof.ref_text
            cache = prof.cache_path(self.settings.profiles_dir, engine_id)
        elif engine.info.voice_cloning:
            raise EngineUnavailable(f"Engine '{engine_id}' needs a voice profile.")

        dictionary = textmod.load_dictionary(params.language, self.settings.dictionaries_dir)
        prepared = textmod.apply_dictionary(raw_text, dictionary)
        segments: list = []
        n_chunks = 0
        for seg in textmod.parse_pauses(prepared):
            if seg.kind == "pause":
                segments.append(audio.silence(seg.seconds, WORK_SR))
                continue
            for chunk in textmod.chunk_text(seg.text):
                wav, sr = engine.synthesize(chunk, params, reference=reference, ref_text=ref_text,
                                            cache_path=cache)
                segments.append(audio.resample(wav, sr, WORK_SR))
                segments.append(audio.silence(params.sentence_pause, WORK_SR))
                n_chunks += 1
        if n_chunks == 0:
            raise ValueError("Nothing to synthesize: the text is empty.")
        return engine_id, segments, n_chunks

    def _finish(self, gen_id: str, segments, params: SynthParams, out_name: str,
                formats: tuple[str, ...]) -> tuple[dict[str, str], float]:
        out_dir = self.settings.outputs_dir / gen_id
        out_dir.mkdir(parents=True, exist_ok=True)
        raw = self.settings.tmp_dir / f"{gen_id}-raw.wav"
        audio.write(raw, audio.concat(segments, WORK_SR), WORK_SR)
        src = raw
        if abs(params.speed - 1.0) > 1e-3:
            sped = self.settings.tmp_dir / f"{gen_id}-speed.wav"
            audio.change_speed(raw, sped, params.speed)
            src = sped
        files = audio.export(src, out_dir / out_name, formats)
        for f in self.settings.tmp_dir.glob(f"{gen_id}-*"):
            f.unlink(missing_ok=True)
        first = next(iter(files.values()))
        return {k: str(v) for k, v in files.items()}, round(audio.duration(first), 2)

    def _run(self, kind: str, title: str, text_for_log: str, voice: VoiceSpec, params: SynthParams,
             formats: tuple[str, ...], render, gen_id: str | None = None) -> Result:
        gen_id = gen_id or uuid.uuid4().hex[:12]
        if self.history.get(gen_id) is None:
            self.history.start(gen_id, kind, voice.engine, voice.profile_id, params.language, title,
                               text_for_log, asdict(params))
        self.history.update(gen_id, status="running")
        t0 = time.time()
        try:
            engine_id, segments, n = render()
            files, seconds = self._finish(gen_id, segments, params, _safe_name(title), formats)
            elapsed = round(time.time() - t0, 2)
            self.history.update(gen_id, status="done", files=files, seconds=seconds, elapsed=elapsed,
                                engine=engine_id)
            return Result(gen_id, files, seconds, elapsed, engine_id, n)
        except Exception as exc:
            self.history.update(gen_id, status="error", error=str(exc), elapsed=round(time.time() - t0, 2))
            raise

    # ---------- public API ----------
    def render_audio(self, text: str, voice: VoiceSpec, params: SynthParams | None = None):
        """Synthesize to memory (no files, no history). Returns (wav float32, sample_rate, engine_id).
        Used by other studios (kids animation, editor) that assemble many lines themselves."""
        params = params or SynthParams()
        engine_id, segments, _ = self._render(text, voice, params)
        wav = audio.concat(segments[:-1] if len(segments) > 1 else segments, WORK_SR)  # drop trailing pause
        if abs(params.speed - 1.0) > 1e-3:
            tmp_in = self.settings.tmp_dir / f"ra-{uuid.uuid4().hex}.wav"
            tmp_out = tmp_in.with_name(tmp_in.stem + "-s.wav")
            audio.write(tmp_in, wav, WORK_SR)
            audio.change_speed(tmp_in, tmp_out, params.speed)
            wav, sr = audio.read(tmp_out)
            wav = audio.resample(wav, sr, WORK_SR)
            tmp_in.unlink(missing_ok=True)
            tmp_out.unlink(missing_ok=True)
        return wav, WORK_SR, engine_id

    def tts(self, text: str, voice: VoiceSpec, params: SynthParams | None = None,
            formats: tuple[str, ...] = ("wav", "mp3"), title: str = "voiceover",
            gen_id: str | None = None) -> Result:
        params = params or SynthParams()
        return self._run("tts", title, text, voice, params, formats,
                         lambda: self._render(text, voice, params), gen_id)

    def dialogue(self, script: str, voices: dict[str, VoiceSpec], params: SynthParams | None = None,
                 formats: tuple[str, ...] = ("wav", "mp3"), title: str = "dialogue",
                 line_pause: float = 0.45, speaker_params: dict[str, dict] | None = None,
                 gen_id: str | None = None) -> Result:
        params = params or SynthParams()
        lines = textmod.parse_dialogue(script)
        missing = sorted({s for s, _ in lines} - set(voices))
        if missing:
            raise ValueError(f"No voice assigned for: {', '.join(missing)}")

        def render():
            all_segments, total, engines = [], 0, set()
            for speaker, line in lines:
                p = SynthParams(**{**asdict(params), **(speaker_params or {}).get(speaker, {})})
                eng, segs, n = self._render(line, voices[speaker], p)
                engines.add(eng)
                all_segments += segs + [audio.silence(line_pause, WORK_SR)]
                total += n
            return "+".join(sorted(engines)), all_segments, total

        return self._run("dialogue", title, script, VoiceSpec(engine="multi"), params, formats, render, gen_id)

    def batch(self, scripts: list[dict], voice: VoiceSpec, params: SynthParams | None = None,
              formats: tuple[str, ...] = ("wav", "mp3")) -> list[dict]:
        """scripts: [{"title": "...", "text": "..."}]. One failure does not stop the batch."""
        results = []
        for item in scripts:
            try:
                r = self.tts(item["text"], voice, params, formats, title=item.get("title", "voiceover"))
                results.append({"title": item.get("title"), "status": "done", **asdict(r)})
            except Exception as exc:  # noqa: BLE001 - reported per item
                results.append({"title": item.get("title"), "status": "error", "error": str(exc)})
        return results

    def enhance(self, src: str | Path, formats: tuple[str, ...] = ("wav", "mp3"), denoise: bool = True,
                title: str = "enhanced") -> Result:
        gen_id = uuid.uuid4().hex[:12]
        self.history.start(gen_id, "enhance", None, None, None, title, str(Path(src).name),
                           {"denoise": denoise})
        t0 = time.time()
        try:
            out_dir = self.settings.outputs_dir / gen_id
            out_dir.mkdir(parents=True, exist_ok=True)
            cleaned = self.settings.tmp_dir / f"{gen_id}-clean.wav"
            audio.clean(src, cleaned, denoise=denoise, normalize=True, sr=48000)
            files = {k: str(v) for k, v in audio.export(cleaned, out_dir / _safe_name(title), formats,
                                                         normalize=False).items()}
            cleaned.unlink(missing_ok=True)
            seconds = round(audio.duration(next(iter(files.values()))), 2)
            elapsed = round(time.time() - t0, 2)
            self.history.update(gen_id, status="done", files=files, seconds=seconds, elapsed=elapsed)
            return Result(gen_id, files, seconds, elapsed, "ffmpeg", 0)
        except Exception as exc:
            self.history.update(gen_id, status="error", error=str(exc))
            raise


def _safe_name(title: str) -> str:
    import re
    s = re.sub(r"[^\w\-]+", "_", title.strip(), flags=re.UNICODE).strip("_")
    return (s or "audio")[:60]


def load_batch_file(path: Path) -> list[dict]:
    """A .json list of {title,text}, or a folder of .txt files (title = file name)."""
    path = Path(path)
    if path.is_dir():
        return [{"title": f.stem, "text": f.read_text(encoding="utf-8")} for f in sorted(path.glob("*.txt"))]
    return json.loads(path.read_text(encoding="utf-8"))
