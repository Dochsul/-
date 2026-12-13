"""Engine registry. Add a new model = add a TTSEngine subclass here."""

from __future__ import annotations

from .base import EngineInfo, EngineUnavailable, SynthParams, TTSEngine
from .chatterbox_engine import ChatterboxEngine
from .espeak_engine import EspeakEngine
from .qwen3_engine import Qwen3Engine

ENGINES: dict[str, type[TTSEngine]] = {
    ChatterboxEngine.info.id: ChatterboxEngine,
    Qwen3Engine.info.id: Qwen3Engine,
    EspeakEngine.info.id: EspeakEngine,
}

_instances: dict[str, TTSEngine] = {}


def get_engine(engine_id: str) -> TTSEngine:
    if engine_id not in ENGINES:
        raise EngineUnavailable(f"Unknown engine '{engine_id}'. Known: {', '.join(ENGINES)}")
    if engine_id not in _instances:
        _instances[engine_id] = ENGINES[engine_id]()
    return _instances[engine_id]


def list_engines() -> list[EngineInfo]:
    return [cls.describe() for cls in ENGINES.values()]


def default_engine(preferred: str | None = None, cloning: bool = True) -> str:
    if preferred:
        return preferred
    for cls in ENGINES.values():
        if (cls.info.voice_cloning or not cloning) and cls.check()[0]:
            return cls.info.id
    return EspeakEngine.info.id


__all__ = ["ENGINES", "EngineInfo", "EngineUnavailable", "SynthParams", "TTSEngine",
           "get_engine", "list_engines", "default_engine"]
