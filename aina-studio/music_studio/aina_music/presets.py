"""Turn a user request into a music-model prompt (caption + lyrics + metadata).

Kinds: song (vocals), kids_song (educational, vocals), instrumental, cinematic (background
score), sfx (short sound effect). Voices: female, male, duet, child_like (a STYLISED young
cartoon timbre produced by the model - never a clone of a real child), choir, none.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

LANGS = {"ru": "ru", "en": "en", "fr": "fr"}

VOICES = {
    "female": "clear warm female lead vocal",
    "male": "clear warm male lead vocal",
    "duet": "male and female duet vocals",
    "child_like": "bright cute cartoon-style high-pitched young-sounding lead vocal, gentle and playful",
    "choir": "small friendly choir vocals",
    "none": "",
}

KINDS = {
    "song": {"base": "", "vocals": True, "bpm": 110, "duration": 90},
    "kids_song": {"base": "cheerful children's educational song, simple catchy melody, clear diction, "
                          "repetitive chorus, warm and gentle, family friendly, no harsh sounds",
                  "vocals": True, "bpm": 105, "duration": 60},
    "instrumental": {"base": "instrumental track", "vocals": False, "bpm": 100, "duration": 60},
    "cinematic": {"base": "cinematic background score, orchestral, evolving dynamics, film soundtrack, "
                          "no vocals, leaves room for voice-over", "vocals": False, "bpm": 80, "duration": 60},
    "sfx": {"base": "short sound effect, isolated, no music, no vocals", "vocals": False, "bpm": None,
            "duration": 10},
}

MOODS = {"happy", "calm", "sad", "epic", "playful", "tender", "energetic", "mysterious", "romantic", "inspiring"}

# ACE-Step sings roughly 2-3 lyric lines per 10 s at ~100 bpm, plus intro/outro.
SECONDS_PER_LINE = 4.2
MIN_SONG_S, MAX_SONG_S = 10, 600


@dataclass
class MusicRequest:
    kind: str = "song"
    description: str = ""                  # free text from the user (genre, instruments, story)
    lyrics: str = ""                       # user's ORIGINAL lyrics; [Verse]/[Chorus] tags allowed
    language: str = "en"
    voice: str = "female"
    genre: str = ""
    mood: str = ""
    bpm: int | None = None
    duration: float | None = None          # seconds; None = fit to lyrics
    key: str = ""
    seed: int = 42
    instruments: list[str] = field(default_factory=list)


def lyric_lines(lyrics: str) -> list[str]:
    return [ln for ln in (x.strip() for x in lyrics.splitlines()) if ln and not re.fullmatch(r"\[.*\]", ln)]


def fit_duration(lyrics: str, requested: float | None, kind: str) -> float:
    """A duration long enough for every lyric line to be sung (the model skips lines otherwise)."""
    default = KINDS[kind]["duration"]
    need = 0.0
    if lyrics.strip():
        need = 8 + SECONDS_PER_LINE * len(lyric_lines(lyrics))  # + intro/outro
    dur = max(requested or default, need)
    return float(min(max(dur, MIN_SONG_S if kind != "sfx" else 3), MAX_SONG_S))


def structure(lyrics: str) -> str:
    """Add [Verse]/[Chorus] tags if the user wrote plain lines."""
    if re.search(r"^\s*\[.+\]\s*$", lyrics, re.M):
        return lyrics.strip()
    stanzas = [s.strip() for s in re.split(r"\n\s*\n", lyrics.strip()) if s.strip()]
    tags = ["[Verse 1]", "[Chorus]", "[Verse 2]", "[Chorus]", "[Bridge]", "[Chorus]"]
    return "\n\n".join(f"{tags[i % len(tags)]}\n{s}" for i, s in enumerate(stanzas))


def build(req: MusicRequest) -> dict:
    if req.kind not in KINDS:
        raise ValueError(f"Unknown kind '{req.kind}'. Use one of: {', '.join(KINDS)}")
    if req.language not in LANGS:
        raise ValueError("Language must be ru, en or fr")
    if req.voice not in VOICES:
        raise ValueError(f"Unknown voice '{req.voice}'. Use one of: {', '.join(VOICES)}")
    k = KINDS[req.kind]
    sings = k["vocals"] and req.voice != "none"
    if sings and not req.lyrics.strip():
        raise ValueError("A song with vocals needs lyrics (the model sings the text you give; "
                         "write original lyrics or ask the Director agent to write them).")
    bpm = req.bpm or k["bpm"]
    parts = [k["base"], req.genre, req.description,
             ", ".join(req.instruments), f"{req.mood} mood" if req.mood else "",
             VOICES[req.voice] if sings else "", f"{bpm} bpm" if bpm else ""]
    caption = ", ".join(p.strip() for p in parts if p and p.strip())[:500]
    lyrics = structure(req.lyrics) if sings else "[Instrumental]"
    return {
        "caption": caption,
        "lyrics": lyrics,
        "language": LANGS[req.language] if sings else "unknown",
        "instrumental": not sings,
        "bpm": bpm,
        "duration": fit_duration(req.lyrics if sings else "", req.duration, req.kind),
        "keyscale": req.key,
        "seed": req.seed,
    }
