"""End-to-end generation through the real pipeline.

The cloning engines (chatterbox, qwen3) need model weights; when they are not installed these
tests use the eSpeak engine, which exercises everything except the neural model itself.
test_cloning_engine_end_to_end runs only where a cloning engine is available (AINA_TEST_CLONING=1).
"""

import os

import pytest

from aina_voice import audio
from aina_voice.engines import EngineUnavailable, SynthParams, get_engine
from aina_voice.pipeline import Studio, VoiceSpec
from conftest import needs_espeak


@needs_espeak
@pytest.mark.parametrize("lang,phrase", [
    ("ru", "Витамин D3 помогает усваивать кальций. [pause 0.5] Норма HbA1c ниже шести процентов."),
    ("fr", "La vitamine D3 aide à absorber le calcium."),
    ("en", "Vitamin D3 helps the body absorb calcium."),
])
def test_tts_all_languages_wav_and_mp3(settings, lang, phrase):
    studio = Studio(settings)
    r = studio.tts(phrase, VoiceSpec(engine="espeak"), SynthParams(language=lang), title=f"test_{lang}")
    assert set(r.files) == {"wav", "mp3"}
    assert r.seconds > 1.0
    for f in r.files.values():
        assert os.path.getsize(f) > 2000
    rec = studio.history.get(r.id)
    assert rec["status"] == "done" and rec["engine"] == "espeak"


@needs_espeak
def test_pause_and_speed_change_duration(settings):
    studio = Studio(settings)
    base = studio.tts("Один. Два.", VoiceSpec(engine="espeak"), SynthParams(language="ru"))
    paused = studio.tts("Один. [pause 2] Два.", VoiceSpec(engine="espeak"), SynthParams(language="ru"))
    fast = studio.tts("Один. Два.", VoiceSpec(engine="espeak"), SynthParams(language="ru", speed=1.5))
    assert paused.seconds - base.seconds > 1.5
    assert fast.seconds < base.seconds


@needs_espeak
def test_long_text_is_chunked(settings):
    studio = Studio(settings)
    long_text = "Пищевые волокна снижают уровень холестерина и поддерживают микробиоту. " * 25
    r = studio.tts(long_text, VoiceSpec(engine="espeak"), SynthParams(language="ru"), formats=("mp3",))
    assert r.chunks >= 7
    assert r.seconds > 60


@needs_espeak
def test_dialogue_multiple_voices(settings):
    studio = Studio(settings)
    script = "Anna: Привет, Лео!\nLeo: Привет, Анна! Пойдём есть яблоки."
    r = studio.dialogue(script, {"Anna": VoiceSpec(engine="espeak"), "Leo": VoiceSpec(engine="espeak")},
                        SynthParams(language="ru"),
                        speaker_params={"Anna": {"extra": {"espeak_variant": "f3"}},
                                        "Leo": {"extra": {"espeak_variant": "m3"}}})
    assert r.chunks == 2 and r.seconds > 2  # one chunk per line (short sentences are merged)


def test_dialogue_missing_voice(settings):
    with pytest.raises(ValueError, match="Leo"):
        Studio(settings).dialogue("Anna: a\nLeo: b", {"Anna": VoiceSpec(engine="espeak")})


@needs_espeak
def test_batch_reports_each_item(settings):
    studio = Studio(settings)
    res = studio.batch([{"title": "a", "text": "Первый сценарий."}, {"title": "b", "text": "   "},
                        {"title": "c", "text": "Третий сценарий."}],
                       VoiceSpec(engine="espeak"), SynthParams(language="ru"), formats=("wav",))
    assert [r["status"] for r in res] == ["done", "error", "done"]


@needs_espeak
def test_non_cloning_engine_refuses_profile(settings, voice_wav):
    studio = Studio(settings)
    p = studio.profiles.create("Aina", voice_wav, consent=True)
    with pytest.raises(EngineUnavailable, match="cannot clone"):
        studio.tts("Тест", VoiceSpec(engine="espeak", profile_id=p.id))
    assert studio.history.list()[0]["status"] == "error"


def test_enhance(settings, voice_wav):
    r = Studio(settings).enhance(voice_wav)
    assert set(r.files) == {"wav", "mp3"} and abs(r.seconds - 12) < 0.3


@pytest.mark.skipif(os.environ.get("AINA_TEST_CLONING") != "1",
                    reason="set AINA_TEST_CLONING=1 (and AINA_TEST_REFERENCE=<your recording>) on a machine with weights")
@pytest.mark.parametrize("engine_id", ["chatterbox", "qwen3"])
def test_cloning_engine_end_to_end(settings, voice_wav, engine_id):
    if not get_engine(engine_id).check()[0]:
        pytest.skip(f"{engine_id} not installed")
    ref = os.environ.get("AINA_TEST_REFERENCE", str(voice_wav))
    studio = Studio(settings)
    p = studio.profiles.create("Aina", ref, consent=True, ref_text=os.environ.get("AINA_TEST_REFERENCE_TEXT"))
    r = studio.tts("Добрый день! Сегодня поговорим о витамине D3.", VoiceSpec(engine_id, p.id),
                   SynthParams(language="ru", seed=1))
    assert r.seconds > 1.0
    # Second call reuses the cached speaker conditioning
    assert p.cache_path(settings.profiles_dir, engine_id).exists()
    r2 = studio.tts("Bonjour !", VoiceSpec(engine_id, p.id), SynthParams(language="fr", seed=1))
    assert audio.duration(r2.files["wav"]) > 0.3


@needs_espeak
def test_render_audio_in_memory_respects_speed(settings):
    st = Studio(settings)
    before = len(st.history.list()) if hasattr(st, "history") else None
    w1, sr, eng = st.render_audio("One, two, three, four, five.", VoiceSpec(engine="espeak"),
                                  SynthParams(language="en", speed=1.0))
    w2, _, _ = st.render_audio("One, two, three, four, five.", VoiceSpec(engine="espeak"),
                               SynthParams(language="en", speed=1.5))
    assert eng == "espeak" and sr == 24000 and len(w1) > sr
    assert len(w2) < 0.8 * len(w1)
    if before is not None:
        assert len(st.history.list()) == before  # no history / files for intermediate renders
