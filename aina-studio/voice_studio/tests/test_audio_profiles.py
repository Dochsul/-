import os
import stat

import numpy as np
import pytest

from aina_voice import audio
from aina_voice.profiles import ProfileError, ProfileStore


def test_clean_and_export_formats(tmp_path, voice_wav):
    cleaned = audio.clean(voice_wav, tmp_path / "clean.wav")
    files = audio.export(cleaned, tmp_path / "out", ("wav", "mp3"))
    assert set(files) == {"wav", "mp3"}
    for f in files.values():
        assert f.stat().st_size > 1000
        assert abs(audio.duration(f) - 12.0) < 0.3


def _levels(wav, sr):
    t = np.arange(len(wav)) / sr
    phase = np.sin(2 * np.pi * 1.5 * t)
    stable = np.abs(phase) > 0.3  # ignore on/off transitions
    db = lambda x: 20 * np.log10(np.sqrt(np.mean(x ** 2)))
    return db(wav[(phase <= 0) & stable]), db(wav[(phase > 0) & stable])


def test_denoise_lowers_noise_between_words_keeps_speech(tmp_path):
    sr = 24000
    rng = np.random.default_rng(1)
    t = np.arange(sr * 6) / sr
    speech = 0.3 * np.sin(2 * np.pi * 200 * t) * (np.sin(2 * np.pi * 1.5 * t) > 0)  # talk / pause / talk
    src = audio.write(tmp_path / "mix.wav", (speech + 0.02 * rng.standard_normal(len(t))).astype(np.float32), sr)
    gap_in, speech_in = _levels(audio.read(src)[0], sr)
    gap_out, speech_out = _levels(audio.read(audio.clean(src, tmp_path / "den.wav", normalize=False))[0], sr)
    assert gap_in - gap_out > 10           # noise in pauses at least 10 dB lower
    assert abs(speech_in - speech_out) < 1  # speech level preserved


def test_speed_change_keeps_content(tmp_path, voice_wav):
    out = audio.change_speed(voice_wav, tmp_path / "fast.wav", 1.25)
    assert abs(audio.duration(out) - 12.0 / 1.25) < 0.3


def test_profile_requires_consent(settings, voice_wav):
    store = ProfileStore(settings.profiles_dir)
    with pytest.raises(ProfileError, match="Consent"):
        store.create("Aina", voice_wav, consent=False)


def test_profile_rejects_too_short(settings, tmp_path):
    short = audio.write(tmp_path / "s.wav", np.zeros(24000, dtype=np.float32), 24000)
    with pytest.raises(ProfileError, match="too short"):
        ProfileStore(settings.profiles_dir).create("Aina", short, consent=True)


def test_profile_lifecycle_and_private_permissions(settings, voice_wav):
    store = ProfileStore(settings.profiles_dir)
    p = store.create("Aina Voice", voice_wav, consent=True, language="ru", ref_text="Привет")
    pdir = settings.profiles_dir / p.id
    assert stat.S_IMODE(os.stat(pdir).st_mode) == 0o700
    assert stat.S_IMODE(os.stat(pdir / "reference.wav").st_mode) == 0o600
    assert p.consent["given"] is True and p.reference_sha256
    assert abs(p.reference_seconds - 12.0) < 0.3
    assert [x.id for x in store.list()] == [p.id]
    # Reused without re-processing: same object back from disk
    assert store.get(p.id).reference_sha256 == p.reference_sha256
    cache = p.cache_path(settings.profiles_dir, "chatterbox")
    cache.write_bytes(b"x")
    store.update(p.id, ref_text="Новый текст")  # changing ref_text invalidates cached prompts
    assert not cache.exists()
    store.delete(p.id)
    assert not pdir.exists()


def test_profile_id_validation(settings):
    with pytest.raises(ProfileError):
        ProfileStore(settings.profiles_dir).get("../../etc")
