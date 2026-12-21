"""Series bible and episode script data model (JSON on disk).

Character consistency across all episodes comes from ONE canonical description per
character (appearance, proportions, outfit, colours, voice, personality) that every
image/video prompt and voice call is built from, plus a fixed seed and optional
reference sheets / LoRA. Nothing here is specific to any series.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .age import get_band
from .formats import get_format

HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


@dataclass
class Voice:
    engine: str = "qwen3"                 # voice studio engine id
    profile_id: str | None = None         # a consented voice profile (adult voice actor, or the owner)
    design_prompt: str = ""               # for an ORIGINAL synthetic voice (Qwen3-TTS VoiceDesign)
    speed: float = 1.0
    espeak_variant: str | None = None     # draft voice for animatics without neural models


@dataclass
class Character:
    id: str
    name: dict[str, str]                  # per language: {"ru": "...", "en": "..."}
    kind: str                             # what it is: "small cloud", "hedgehog inventor"...
    personality: list[str]
    appearance: str                       # canonical visual description, reused verbatim in every prompt
    proportions: str
    outfit: str
    colors: list[str]                     # hex palette of the character
    voice: Voice = field(default_factory=Voice)
    catchphrase: dict[str, str] = field(default_factory=dict)
    never: list[str] = field(default_factory=list)  # things this character never does/looks like
    seed: int = 0
    reference_images: list[str] = field(default_factory=list)
    lora: str | None = None


@dataclass
class StyleGuide:
    render: str                           # e.g. "soft 3D family CGI, rounded shapes, matte materials"
    lighting: str
    palette: list[str]
    camera: str
    negative: str = "scary, dark horror, violence, weapons, realistic gore, flashing lights, text, logos, watermark"


@dataclass
class Series:
    id: str
    title: dict[str, str]
    logline: dict[str, str]
    age_band: str
    languages: list[str]
    world: str
    learning_pillars: list[str]
    style: StyleGuide
    characters: list[Character]
    status: str = "concept"               # concept | pilot | production

    def character(self, cid: str) -> Character:
        for c in self.characters:
            if c.id == cid:
                return c
        raise KeyError(f"Character '{cid}' is not in series '{self.id}'")


@dataclass
class Line:
    character: str
    text: str
    emotion: str = "warm"


@dataclass
class Scene:
    id: str
    setting: str
    characters: list[str]
    action: str
    camera: str = "medium shot, slow push-in"
    duration_s: float = 6.0
    shots: int = 1
    lines: list[Line] = field(default_factory=list)
    song: str = ""                        # lyrics sung in this scene, if any
    sfx: list[str] = field(default_factory=list)


@dataclass
class Episode:
    series_id: str
    number: int
    title: str
    language: str
    format: str
    learning_goal: str
    key_words: list[str]
    scenes: list[Scene]

    @property
    def duration_s(self) -> float:
        return round(sum(s.duration_s for s in self.scenes), 2)


# ---------- prompts used by the image/video stage (module 2) ----------

def character_prompt(series: Series, cid: str) -> str:
    c = series.character(cid)
    return (f"{c.kind}: {c.appearance}. Proportions: {c.proportions}. Outfit: {c.outfit}. "
            f"Colours {', '.join(c.colors)}.")


def scene_prompt(series: Series, scene: Scene) -> dict:
    chars = " ".join(character_prompt(series, cid) for cid in scene.characters)
    seed = sum(series.character(cid).seed for cid in scene.characters) or 1
    return {
        "prompt": (f"{series.style.render}. {series.style.lighting}. World: {series.world}. "
                   f"Setting: {scene.setting}. {chars} Action: {scene.action}. Camera: {scene.camera}."),
        "negative": series.style.negative,
        "seed": seed,
        "reference_images": [p for cid in scene.characters for p in series.character(cid).reference_images],
    }


# ---------- load / save / validate ----------

def _build(cls, data):
    return cls(**data)


def series_from_dict(d: dict) -> Series:
    d = dict(d)
    d["style"] = StyleGuide(**d["style"])
    chars = []
    for c in d["characters"]:
        c = dict(c)
        c["voice"] = Voice(**c.get("voice", {}))
        chars.append(Character(**c))
    d["characters"] = chars
    return Series(**d)


def episode_from_dict(d: dict) -> Episode:
    d = dict(d)
    scenes = []
    for s in d["scenes"]:
        s = dict(s)
        s["lines"] = [Line(**ln) for ln in s.get("lines", [])]
        scenes.append(Scene(**s))
    d["scenes"] = scenes
    return Episode(**d)


def load_series(path: str | Path) -> Series:
    s = series_from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
    validate_series(s)
    return s


def load_episode(path: str | Path) -> Episode:
    return episode_from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def save(obj, path: str | Path) -> Path:
    Path(path).write_text(json.dumps(asdict(obj), ensure_ascii=False, indent=2), encoding="utf-8")
    return Path(path)


def validate_series(s: Series) -> None:
    get_band(s.age_band)
    problems = []
    if not re.fullmatch(r"[a-z0-9-]{2,40}", s.id):
        problems.append("series id must be lowercase letters, digits, dashes")
    for lang in s.languages:
        if lang not in s.title:
            problems.append(f"title missing for language '{lang}'")
    for hexv in s.style.palette:
        if not HEX.match(hexv):
            problems.append(f"bad palette colour {hexv}")
    ids = [c.id for c in s.characters]
    if len(ids) != len(set(ids)):
        problems.append("duplicate character ids")
    for c in s.characters:
        for lang in s.languages:
            if lang not in c.name:
                problems.append(f"character {c.id}: name missing for '{lang}'")
        for hexv in c.colors:
            if not HEX.match(hexv):
                problems.append(f"character {c.id}: bad colour {hexv}")
        if len(c.appearance) < 40:
            problems.append(f"character {c.id}: appearance too vague for consistent generation")
        if c.voice.profile_id is None and not c.voice.design_prompt and not c.voice.espeak_variant:
            problems.append(f"character {c.id}: no voice defined")
    if problems:
        raise ValueError("Invalid series bible:\n- " + "\n- ".join(problems))


def validate_episode_refs(series: Series, ep: Episode) -> list[str]:
    problems = []
    get_format(ep.format)
    if ep.series_id != series.id:
        problems.append(f"episode belongs to '{ep.series_id}', not '{series.id}'")
    if ep.language not in series.languages:
        problems.append(f"language '{ep.language}' not in series languages")
    known = {c.id for c in series.characters}
    for sc in ep.scenes:
        for cid in set(sc.characters) | {ln.character for ln in sc.lines}:
            if cid not in known:  # a narrator is a character too: it needs a defined voice
                problems.append(f"scene {sc.id}: unknown character '{cid}'")
    return problems
