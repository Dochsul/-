"""Real sung songs for episodes via the Music Studio (ACE-Step 1.5, MIT).

The song is generated from the scene's lyrics with a stylised, clearly synthetic young-sounding voice
(never a clone of a real child), at a tempo inside the age band's range, and every take is checked
with Whisper so the words are actually sung and intelligible. Returns None when the Music Studio is
not installed, so the episode falls back to the marked spoken placeholder instead of faking a song.
"""

from __future__ import annotations

import json
import zlib
from pathlib import Path
from typing import Callable

import numpy as np

from aina_voice import audio

from .age import get_band
from .bible import Series

Singer = Callable[[str, str, str], tuple[np.ndarray, int, dict]]


def _cached(cache_dir: Path | None, scene_id: str, language: str):
    if cache_dir is None:
        return None
    wav, meta = cache_dir / f"{scene_id}_{language}.wav", cache_dir / f"{scene_id}_{language}.json"
    if wav.exists() and meta.exists():
        data, sr = audio.read(wav)
        return data, sr, json.loads(meta.read_text(encoding="utf-8"))
    return None


def make_singer(series: Series, takes: int = 3, voice: str = "child_like",
                cache_dir: Path | None = None) -> Singer | None:
    """`cache_dir` keeps every finished song (<scene>_<lang>.wav + .json) so an episode can be re-assembled
    later without the music model loaded; songs found there are reused, never re-generated."""
    try:
        from aina_music.presets import MusicRequest
        from aina_music.studio import MusicStudio, check
        ready = check()[0]
    except ImportError:
        ready = False
    if not ready:
        if cache_dir is None or not any(Path(cache_dir).glob("*.wav")):
            return None

        def sing_cached(scene_id: str, lyrics: str, language: str):
            hit = _cached(Path(cache_dir), scene_id, language)
            if hit is None:
                raise RuntimeError(f"song {scene_id}/{language} is not in {cache_dir} and the Music Studio is not installed")
            return hit
        return sing_cached
    band = get_band(series.age_band)
    bpm = (band.music_bpm[0] + band.music_bpm[1]) // 2
    studio = MusicStudio()

    def sing(scene_id: str, lyrics: str, language: str) -> tuple[np.ndarray, int, dict]:
        hit = _cached(Path(cache_dir) if cache_dir else None, scene_id, language)
        if hit is not None:
            return hit
        seed = zlib.crc32(f"{series.id}:{scene_id}:{language}".encode()) % 100000
        req = MusicRequest(kind="kids_song", lyrics=lyrics, language=language, voice=voice, mood="warm, playful",
                           description="gentle acoustic instruments, ukulele, glockenspiel, soft percussion, "
                                       "simple singable melody", bpm=bpm, seed=seed)
        meta = studio.generate(req, title=f"{series.id}-{scene_id}-{language}", takes=takes)
        wav, sr = audio.read(meta["files"]["wav"])
        if cache_dir is not None:
            Path(cache_dir).mkdir(parents=True, exist_ok=True)
            audio.write(Path(cache_dir) / f"{scene_id}_{language}.wav", wav, sr)
            (Path(cache_dir) / f"{scene_id}_{language}.json").write_text(
                json.dumps(meta, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        return wav, sr, meta

    return sing
