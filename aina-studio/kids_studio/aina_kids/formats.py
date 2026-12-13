"""Output formats. Durations in seconds."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Format:
    id: str
    label: str
    min_s: float
    max_s: float
    aspect: str           # "9:16" | "16:9"
    assembled: bool = False  # built from finished episodes rather than written


FORMATS: dict[str, Format] = {
    "micro": Format("micro", "Short episode, 15-60 s", 15, 60, "9:16"),
    "shorts": Format("shorts", "YouTube Shorts (up to 3 min, vertical)", 15, 180, "9:16"),
    "song": Format("song", "Music cartoon / educational song", 60, 300, "16:9"),
    "lesson": Format("lesson", "Educational clip", 60, 360, "16:9"),
    "episode": Format("episode", "Series episode, 3-15 min", 180, 900, "16:9"),
    "compilation": Format("compilation", "Themed compilation, up to 60 min", 600, 3600, "16:9", assembled=True),
}

RESOLUTIONS = {"9:16": (1080, 1920), "16:9": (1920, 1080)}


def get_format(format_id: str) -> Format:
    if format_id not in FORMATS:
        raise ValueError(f"Unknown format '{format_id}'. Use one of: {', '.join(FORMATS)}")
    return FORMATS[format_id]
