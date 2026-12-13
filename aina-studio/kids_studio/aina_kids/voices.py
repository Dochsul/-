"""Character voices through AINA VOICE STUDIO.

Order of preference for each character:
1. voice.profile_id  - an existing profile (a consenting adult voice actor, or a designed voice)
2. voice.design_prompt + Qwen3-TTS installed - design an ORIGINAL synthetic voice once, save it
   as a profile, then clone it for every line (identical voice in every episode)
3. draft: eSpeak variant - robotic placeholder for animatics only (marked as draft)
Real children's voices are never cloned.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from aina_voice import audio
from aina_voice.engines import SynthParams, get_engine
from aina_voice.pipeline import Studio, VoiceSpec

from .age import get_band
from .bible import Character, Series

DRAFT_VARIANTS = ["f3", "m3", "f5", "m7", "f2", "m2", "f4", "m4"]

# ~8-12 s of varied speech: a good reference for cloning the designed voice in every episode
DESIGN_LINE = {
    "ru": "Привет! Давай вместе посмотрим, что сегодня интересного вокруг. Вот зелёный холм, "
          "большое дерево и голубое небо. Раз, два, три - начинаем!",
    "en": "Hello! Let's look together at what's interesting around us today. Here is a green hill, "
          "a big tree and a blue sky. One, two, three - let's begin!",
    "fr": "Bonjour ! Regardons ensemble ce qu'il y a d'intéressant aujourd'hui. Voici une colline verte, "
          "un grand arbre et un ciel bleu. Un, deux, trois - on commence !",
}


class CharacterVoices:
    def __init__(self, series: Series, studio: Studio, allow_draft: bool = True):
        self.series, self.studio, self.allow_draft = series, studio, allow_draft
        self.band = get_band(series.age_band)
        self.drafts: set[str] = set()
        self.changed = False  # bible updated with new profile ids -> caller should save it

    def _ensure_profile(self, c: Character, language: str) -> str | None:
        if c.voice.profile_id:
            return c.voice.profile_id
        if not c.voice.design_prompt or not get_engine("qwen3").check()[0]:
            return None
        from aina_voice.engines.qwen3_engine import design_voice
        line = DESIGN_LINE.get(language, DESIGN_LINE["en"])
        if c.catchphrase.get(language):
            line = f"{c.catchphrase[language]} {line}"
        wav, sr = design_voice(line, c.voice.design_prompt, language, seed=c.seed)
        with tempfile.TemporaryDirectory() as tmp:
            ref = audio.write(Path(tmp) / "designed.wav", wav, sr)
            prof = self.studio.profiles.create_designed(
                f"{self.series.id}:{c.id}", ref, c.voice.design_prompt, language, ref_text=line)
        c.voice.profile_id = prof.id
        c.voice.engine = "qwen3"
        self.changed = True
        return prof.id

    def spec(self, cid: str, language: str) -> tuple[VoiceSpec, SynthParams]:
        c = self.series.character(cid)
        speed = round(self.band.speech_rate_factor * c.voice.speed, 3)
        params = SynthParams(language=language, speed=speed, seed=c.seed or None)
        pid = self._ensure_profile(c, language)
        if pid and get_engine(c.voice.engine).check()[0]:
            return VoiceSpec(engine=c.voice.engine, profile_id=pid), params
        if not self.allow_draft:
            raise RuntimeError(f"No production voice for '{cid}': install qwen-tts or chatterbox, "
                               "or set voice.profile_id.")
        self.drafts.add(cid)
        idx = [x.id for x in self.series.characters].index(cid)
        params.extra = {"espeak_variant": c.voice.espeak_variant or DRAFT_VARIANTS[idx % len(DRAFT_VARIANTS)]}
        return VoiceSpec(engine="espeak"), params

    def say(self, cid: str, text: str, language: str):
        voice, params = self.spec(cid, language)
        return self.studio.render_audio(text, voice, params)
