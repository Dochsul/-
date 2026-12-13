"""Real sung songs for episodes via the Music Studio (ACE-Step 1.5, MIT).

The song is generated from the scene's lyrics with a stylised, clearly synthetic young-sounding voice
(never a clone of a real child), at a tempo inside the age band's range, and every take is checked
with Whisper so the words are actually sung and intelligible. Returns None when the Music Studio is
not installed, so the episode falls back to the marked spoken placeholder instead of faking a song.
"""

from __future__ import annotations

import zlib
from typing import Callable

import numpy as np

from aina_voice import audio

from .age import get_band
from .bible import Series

Singer = Callable[[str, str, str], tuple[np.ndarray, int, dict]]


def make_singer(series: Series, takes: int = 3, voice: str = "child_like") -> Singer | None:
    try:
        from aina_music.presets import MusicRequest
        from aina_music.studio import MusicStudio, check
    except ImportError:
        return None
    if not check()[0]:
        return None
    band = get_band(series.age_band)
    bpm = (band.music_bpm[0] + band.music_bpm[1]) // 2
    studio = MusicStudio()

    def sing(scene_id: str, lyrics: str, language: str) -> tuple[np.ndarray, int, dict]:
        seed = zlib.crc32(f"{series.id}:{scene_id}:{language}".encode()) % 100000
        req = MusicRequest(kind="kids_song", lyrics=lyrics, language=language, voice=voice, mood="warm, playful",
                           description="gentle acoustic instruments, ukulele, glockenspiel, soft percussion, "
                                       "simple singable melody", bpm=bpm, seed=seed)
        meta = studio.generate(req, title=f"{series.id}-{scene_id}-{language}", takes=takes)
        wav, sr = audio.read(meta["files"]["wav"])
        return wav, sr, meta

    return sing
