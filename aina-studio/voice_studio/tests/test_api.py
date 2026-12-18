import time

import pytest
from fastapi.testclient import TestClient

from aina_voice.api import create_app
from aina_voice.config import load_settings
from conftest import needs_espeak


def _wait(client, job_id, headers=None, timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        j = client.get(f"/api/jobs/{job_id}", headers=headers).json()
        if j["status"] in ("done", "error"):
            return j
        time.sleep(0.2)
    raise AssertionError("job timed out")


@pytest.fixture
def client(settings):
    return TestClient(create_app(settings))


def test_health_engines_hardware(client):
    assert client.get("/api/health").json()["ok"] is True
    ids = {e["id"] for e in client.get("/api/engines").json()}
    assert {"chatterbox", "qwen3", "espeak"} <= ids
    hw = client.get("/api/hardware").json()
    assert "recommendation" in hw and hw["cpu_cores"] >= 1


def test_web_ui_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "AINA" in r.text
    assert client.get("/manifest.json").json()["short_name"] == "AINA Voice"


def test_profile_upload_requires_consent(client, voice_wav):
    with open(voice_wav, "rb") as f:
        r = client.post("/api/profiles", data={"name": "Aina", "consent": "false"},
                        files={"audio_file": ("v.wav", f, "audio/wav")})
    assert r.status_code == 400
    assert client.get("/api/profiles").json() == []


def test_profile_upload_list_reference_delete(client, voice_wav):
    with open(voice_wav, "rb") as f:
        r = client.post("/api/profiles", data={"name": "Aina", "consent": "true", "language": "fr"},
                        files={"audio_file": ("v.wav", f, "audio/wav")})
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    assert client.get("/api/profiles").json()[0]["language"] == "fr"
    ref = client.get(f"/api/profiles/{pid}/reference")
    assert ref.status_code == 200 and ref.content[:4] == b"RIFF"
    assert client.delete(f"/api/profiles/{pid}").status_code == 200
    assert client.get("/api/profiles").json() == []


@needs_espeak
def test_tts_job_and_download(client):
    r = client.post("/api/tts", json={"text": "Привет! Это тест.", "engine": "espeak", "language": "ru"})
    j = _wait(client, r.json()["job_id"])
    assert j["status"] == "done", j
    gid = j["result"]["id"]
    mp3 = client.get(f"/api/files/{gid}/mp3")
    assert mp3.status_code == 200 and mp3.headers["content-type"] == "audio/mpeg" and len(mp3.content) > 1000
    hist = client.get("/api/history").json()
    assert hist[0]["id"] == gid and hist[0]["status"] == "done"


def test_tts_job_error_is_reported(client):
    r = client.post("/api/tts", json={"text": "Привет", "engine": "nope"})
    j = _wait(client, r.json()["job_id"])
    assert j["status"] == "error" and "Unknown engine" in j["error"]


def test_validation(client):
    assert client.post("/api/tts", json={"text": "", "engine": "espeak"}).status_code == 422
    assert client.post("/api/tts", json={"text": "a", "speed": 5}).status_code == 422
    assert client.get("/api/files/doesnotexist/mp3").status_code == 404


@needs_espeak
def test_enhance_endpoint(client, voice_wav):
    with open(voice_wav, "rb") as f:
        r = client.post("/api/enhance", files={"audio_file": ("noisy.wav", f, "audio/wav")})
    j = _wait(client, r.json()["job_id"])
    assert j["status"] == "done" and set(j["result"]["files"]) == {"wav", "mp3"}


def test_token_required_when_configured(tmp_path, monkeypatch):
    monkeypatch.setenv("AINA_DATA_DIR", str(tmp_path / "d"))
    monkeypatch.setenv("AINA_TOKEN", "s3cret-token")
    client = TestClient(create_app(load_settings()))
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/profiles").status_code == 401
    assert client.get("/api/profiles", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/api/profiles", headers={"Authorization": "Bearer s3cret-token"}).status_code == 200
    assert client.get("/api/profiles?token=s3cret-token").status_code == 200
