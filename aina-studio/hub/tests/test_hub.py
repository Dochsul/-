import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aina_hub.app import create_app
from aina_voice.config import load_settings


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("AINA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AINA_TOKEN", "s3cret-token")
    for v in ("AINA_ACE_HOME", "AINA_ACE_ROOT", "AINA_ACE_PYTHON", "AINA_ACE_CHECKPOINTS", "AINA_FLUX2_DIR",
              "AINA_WAN_DIR", "AINA_WAN_TEXT_DIR"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("AINA_WAN_DIR", str(tmp_path / "no-wan"))
    s = load_settings()
    return TestClient(create_app(s)), s


H = {"Authorization": "Bearer s3cret-token"}


def test_token_required_everywhere(client):
    c, _ = client
    assert c.get("/api/health").status_code == 200
    for path in ("/api/studios", "/api/library", "/api/kids/projects", "/voice/api/profiles"):
        assert c.get(path).status_code == 401, path
        assert c.get(path, headers={"Authorization": "Bearer wrong"}).status_code == 401, path
    assert c.get("/api/studios", headers=H).status_code == 200


def test_ui_and_voice_ui_served(client):
    c, _ = client
    r = c.get("/")
    assert r.status_code == 200 and "AINA AI STUDIO" in r.text and 'href="voice/"' in r.text
    assert c.get("/voice/").status_code == 200


def test_studio_status_is_honest_without_models(client):
    c, _ = client
    s = c.get("/api/studios", headers=H).json()
    assert s["voice"]["ok"] is True
    assert s["video"]["ok"] is False and "install_wan.sh" in s["video"]["detail"]
    assert s["director"]["ok"] is False and "video" in s["director"]["detail"]


def test_media_only_inside_private_data(client, tmp_path):
    c, s = client
    inside = s.data_dir / "music" / "x" / "track.mp3"
    inside.parent.mkdir(parents=True)
    inside.write_bytes(b"ID3fake")
    outside = tmp_path / "secret.mp3"
    outside.write_bytes(b"x")
    assert c.get("/api/media", params={"path": str(inside), "token": "s3cret-token"}).status_code == 200
    assert c.get("/api/media", params={"path": str(outside), "token": "s3cret-token"}).status_code == 403
    traversal = str(s.data_dir / ".." / "secret.mp3")
    assert c.get("/api/media", params={"path": traversal, "token": "s3cret-token"}).status_code == 403
    bad_ext = s.data_dir / "voice_profiles" / "p.npy"
    bad_ext.parent.mkdir(parents=True, exist_ok=True)
    bad_ext.write_bytes(b"x")
    assert c.get("/api/media", params={"path": str(bad_ext), "token": "s3cret-token"}).status_code == 403


def test_library_lists_results(client):
    c, s = client
    d = s.data_dir / "music" / "20261213-1"
    d.mkdir(parents=True)
    (d / "track.mp3").write_bytes(b"x")
    (d / "meta.json").write_text(json.dumps({"title": "song", "model": "ACE-Step", "generation_seconds": 12}))
    items = c.get("/api/library", headers=H).json()
    assert items[0]["kind"] == "music" and items[0]["files"][0].endswith("track.mp3")


def test_music_validates_before_queueing(client):
    c, _ = client
    r = c.post("/api/music", headers=H, json={"kind": "song", "lyrics": ""})
    assert r.status_code == 400


def test_kids_projects_and_path_escape(client):
    c, _ = client
    ps = c.get("/api/kids/projects", headers=H).json()
    assert any(p["episodes"] for p in ps)
    r = c.post("/api/kids/produce", headers=H, json={"series": "../../../etc/passwd", "episode": "x.json"})
    assert r.status_code == 404


def test_refuses_network_bind_without_token(monkeypatch, tmp_path):
    from aina_hub import app as hub
    monkeypatch.setenv("AINA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AINA_HOST", "0.0.0.0")
    monkeypatch.delenv("AINA_TOKEN", raising=False)
    with pytest.raises(SystemExit):
        hub.serve()


def test_director_writes_plan_and_queues(client, monkeypatch):
    c, s = client
    import aina_director.director as d
    monkeypatch.setattr(d.Director, "run", lambda self, mode="auto", until=None: {"stopped_after": "voice"})
    assert c.post("/api/director", headers=H, json={"brief": "Рассвет в горах", "mode": "bad"}).status_code == 400
    r = c.post("/api/director", headers=H, json={"brief": "Рассвет в горах. Туман уходит.", "scenes": 2,
                                                   "mode": "manual"}).json()
    plan = json.loads((Path(r["project"]) / "plan.json").read_text())
    assert s.data_dir in Path(r["project"]).parents and len(plan["scenes"]) == 2 and r["job_id"]


def test_trends_from_owner_csv(client):
    c, _ = client
    csv = ("Контент,Название видео,Время публикации видео,Продолжительность,Просмотры\n"
           'a1,Песенка про облачко,"Dec 2, 2026",120,300\n')
    r = c.post("/api/trends/channel", headers=H, files={"export": ("t.csv", csv.encode(), "text/csv")})
    assert r.status_code == 200 and r.json()["videos"] == 1 and "markdown" in r.json()


def test_avatar_needs_audio_or_text(client):
    c, _ = client
    r = c.post("/api/avatar", headers=H, files={"photo": ("p.png", b"\x89PNG", "image/png")})
    assert r.status_code == 400
