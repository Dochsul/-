"""AINA AI STUDIO hub: one private web app (iPhone-friendly PWA) for every studio.

  /            hub UI: music, images, video, cartoons, library
  /voice/      Voice Studio (its own UI and /voice/api/...)
  /api/...     hub API, same token rule as the Voice Studio

Security: binds to 127.0.0.1 unless AINA_HOST is set; any non-local address requires AINA_TOKEN.
Every /api call needs "Authorization: Bearer <token>" (media URLs: ?token=...). Files are only served
from inside the private data folder (~/.aina-studio). Nothing is sent to third-party services.

Heavy models run one at a time (single job queue): a 16 GB machine cannot hold two of them.
Run:  python -m aina_hub.app
"""

from __future__ import annotations

import hmac
import json
import mimetypes
import shutil
import time
import uuid
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from aina_voice.api import _save_upload
from aina_voice.api import create_app as create_voice_app
from aina_voice.config import Settings, _private_dir, load_settings
from aina_voice.jobs import JobQueue

WEB_DIR = Path(__file__).parent / "web"
KIDS_PROJECTS = Path(__file__).resolve().parents[2] / "kids_studio" / "projects"
MEDIA = {".mp3", ".wav", ".mp4", ".png", ".jpg", ".jpeg", ".srt", ".json"}


def _studios() -> dict:
    """Which studios are installed on THIS machine (honest status for the UI)."""
    out = {"voice": {"ok": True, "detail": "Voice Studio"}}
    for name, mod in (("music", "aina_music.studio"), ("image", "aina_image.studio"), ("video", "aina_video.studio"),
                      ("avatar", "aina_avatar.studio")):
        try:
            m = __import__(mod, fromlist=["check"])
            ok, detail = m.check()
        except Exception as exc:  # package not installed
            ok, detail = False, f"not installed: {exc}"
        out[name] = {"ok": ok, "detail": detail}
    try:
        import aina_kids  # noqa: F401
        out["kids"] = {"ok": True, "detail": "Kids Animation Studio"}
    except ImportError as exc:
        out["kids"] = {"ok": False, "detail": f"not installed: {exc}"}
    for name, mod, label in (("director", "aina_director.director", "AINA Director"),
                             ("trends", "aina_trends.trends", "Trend Intelligence")):
        try:
            __import__(mod)
            out[name] = {"ok": True, "detail": label}
        except ImportError as exc:
            out[name] = {"ok": False, "detail": f"not installed: {exc}"}
    if out["director"]["ok"]:  # the director films with the image and video studios: it is only as ready as they are
        missing = [k for k in ("image", "video") if not out[k]["ok"]]
        if missing:
            out["director"] = {"ok": False, "detail": "needs " + " + ".join(missing) + " models"}
    return out


class DirectorIn(BaseModel):
    brief: str = Field(..., min_length=3)
    title: str = ""
    language: str = "ru"
    aspect: str = "16:9"
    style: str = "cinematic"
    voice_profile: str | None = None
    scenes: int = Field(4, ge=1, le=12)
    mode: str = "auto"


class MusicIn(BaseModel):
    kind: str = "song"
    description: str = ""
    lyrics: str = ""
    language: str = "ru"
    voice: str = "female"
    genre: str = ""
    mood: str = ""
    bpm: int | None = None
    duration: float | None = None
    seed: int = 42
    takes: int = Field(1, ge=1, le=4)
    title: str = ""


class ImageIn(BaseModel):
    prompt: str
    style: str = "cgi_family"
    size: str = "1:1"
    seed: int = 0
    n: int = Field(1, ge=1, le=4)
    character_sheet: bool = False


class KidsIn(BaseModel):
    series: str
    episode: str


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    data = settings.data_dir.resolve()
    queue = JobQueue(workers=1)
    results: dict[str, dict] = {}
    app = FastAPI(title="AINA AI STUDIO")

    def auth(request: Request) -> None:
        if not settings.token:
            return
        header = request.headers.get("authorization", "")
        supplied = header[7:] if header.lower().startswith("bearer ") else request.query_params.get("token", "")
        if not hmac.compare_digest(supplied.encode(), settings.token.encode()):
            raise HTTPException(401, "Invalid or missing token")

    guarded = [Depends(auth)]

    @app.exception_handler(ValueError)
    async def _bad(_req, exc):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    def submit(kind: str, fn) -> dict:
        def run(job_id: str):
            res = fn()
            results[job_id] = {"kind": kind, **res}
            return res
        job = queue.submit(run)
        return {"job_id": job, "status": queue.state(job)}

    @app.get("/api/health")
    def health():
        return {"ok": True, "auth": bool(settings.token)}

    @app.get("/api/studios", dependencies=guarded)
    def studios():
        return _studios()

    @app.post("/api/music", dependencies=guarded)
    def music(req: MusicIn):
        from aina_music.presets import MusicRequest, build
        from aina_music.studio import MusicStudio
        mr = MusicRequest(kind=req.kind, description=req.description, lyrics=req.lyrics, language=req.language,
                          voice=req.voice, genre=req.genre, mood=req.mood, bpm=req.bpm, duration=req.duration,
                          seed=req.seed)
        build(mr)  # validate now (e.g. a song needs lyrics), not inside the job
        return submit("music", lambda: MusicStudio().generate(mr, title=req.title, takes=req.takes))

    @app.post("/api/image", dependencies=guarded)
    def image(req: ImageIn):
        from aina_image.studio import STYLES, ImageStudio
        if req.style not in STYLES:
            raise ValueError(f"unknown style {req.style}")
        if req.character_sheet:
            return submit("character", lambda: ImageStudio().character_sheet(req.prompt, req.style, req.seed))
        return submit("image", lambda: ImageStudio().generate(req.prompt, req.style, req.size, req.seed, req.n))

    @app.post("/api/image/edit", dependencies=guarded)
    async def image_edit(instruction: str = Form(...), photo: UploadFile = File(...), style: str = Form("photoreal"),
                         seed: int = Form(0)):
        src = _private_dir(data / "uploads") / f"{uuid.uuid4().hex}{Path(photo.filename or 'x.png').suffix[:5]}"
        await _save_upload(photo, src)
        from aina_image.studio import ImageStudio
        return submit("image", lambda: ImageStudio().edit(str(src), instruction, style=style, seed=seed))

    @app.post("/api/video", dependencies=guarded)
    async def video(prompt: str = Form(...), size: str = Form("16:9_draft"), seconds: float = Form(2.0),
                    seed: int = Form(0), photo: UploadFile | None = File(None)):
        from aina_video.studio import SIZES, VideoStudio
        if size not in SIZES:
            raise ValueError(f"unknown size {size}")
        img = None
        if photo is not None and photo.filename:
            img = _private_dir(data / "uploads") / f"{uuid.uuid4().hex}{Path(photo.filename).suffix[:5]}"
            await _save_upload(photo, img)
        return submit("video", lambda: VideoStudio().generate(prompt, image=str(img) if img else None, size=size,
                                                              seconds=min(seconds, 10.0), seed=seed))

    @app.post("/api/avatar", dependencies=guarded)
    async def avatar(photo: UploadFile = File(...), audio: UploadFile | None = File(None), text: str = Form(""),
                     voice_profile: str = Form(""), language: str = Form("ru"), motion: bool = Form(True),
                     seconds: float = Form(3.0)):
        """Talking avatar: photo + (audio file, or text spoken with a private voice profile)."""
        up = _private_dir(data / "uploads")
        img = up / f"{uuid.uuid4().hex}{Path(photo.filename or 'x.png').suffix[:5]}"
        await _save_upload(photo, img)
        snd = None
        if audio is not None and audio.filename:
            snd = up / f"{uuid.uuid4().hex}{Path(audio.filename).suffix[:5]}"
            await _save_upload(audio, snd)
        elif not text.strip():
            raise ValueError("give an audio file or a text to speak")

        def run():
            from aina_avatar.studio import AvatarStudio
            wav = snd
            if wav is None:
                from aina_voice.engines.base import SynthParams
                from aina_voice.pipeline import Studio, VoiceSpec
                spec = VoiceSpec(profile_id=voice_profile) if voice_profile else VoiceSpec()
                wav = Studio(settings).tts(text, spec, SynthParams(language=language), title="avatar-voice").files["wav"]
            return AvatarStudio().talking(str(img), str(wav), motion=motion, motion_seconds=min(seconds, 5.0))
        return submit("avatar", run)

    @app.post("/api/director", dependencies=guarded)
    def director(req: DirectorIn):
        from aina_director.director import Director, draft_plan
        if req.mode not in ("auto", "manual"):
            raise ValueError("mode must be auto or manual")
        folder = _private_dir(data / "director") / f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
        draft_plan(req.brief, req.title, req.language, req.aspect, req.style, req.scenes,
                   req.voice_profile or None).save(folder)
        return {**submit("director", lambda: Director(folder).run(req.mode)), "project": str(folder)}

    @app.post("/api/trends/channel", dependencies=guarded)
    async def trends_channel(export: UploadFile = File(...)):
        """Patterns from the owner's own YouTube Studio CSV export (no keys, no scraping)."""
        from aina_trends.trends import load_studio_csv, report, to_markdown
        src = _private_dir(data / "uploads") / f"{uuid.uuid4().hex}.csv"
        await _save_upload(export, src)
        rep = report(load_studio_csv(src), "мой канал")
        return {**rep, "markdown": to_markdown(rep)}

    @app.get("/api/kids/projects", dependencies=guarded)
    def kids_projects():
        out = []
        for series in sorted(KIDS_PROJECTS.glob("*/series.json")):
            eps = sorted(str(p.relative_to(KIDS_PROJECTS)) for p in (series.parent / "episodes").glob("*.json"))
            out.append({"series": str(series.relative_to(KIDS_PROJECTS)), "episodes": eps})
        return out

    @app.post("/api/kids/produce", dependencies=guarded)
    def kids_produce(req: KidsIn):
        s_path, e_path = (KIDS_PROJECTS / req.series).resolve(), (KIDS_PROJECTS / req.episode).resolve()
        for p in (s_path, e_path):
            if KIDS_PROJECTS.resolve() not in p.parents or not p.exists():
                raise HTTPException(404, "Unknown project file")
        from aina_kids.bible import load_episode, load_series
        from aina_kids.produce import produce
        return submit("kids", lambda: produce(load_series(s_path), load_episode(e_path), bible_path=s_path))

    @app.get("/api/jobs/{job_id}", dependencies=guarded)
    def job(job_id: str):
        state = queue.state(job_id)
        if state is None:
            raise HTTPException(404, "Unknown job")
        out = {"job_id": job_id, "status": state}
        if state == "done":
            out["result"] = results.get(job_id)
        elif state == "error":
            try:
                queue.wait(job_id)
            except Exception as exc:  # noqa: BLE001
                out["error"] = str(exc)
        return out

    @app.get("/api/library", dependencies=guarded)
    def library(limit: int = 60):
        """Recent results of every studio, newest first (from their meta.json / report.json)."""
        items = []
        pattern = {"kids": "**/report.json", "director": "*/plan.json"}
        for kind, folder in (("music", "music"), ("image", "images"), ("video", "video"), ("avatar", "avatars"),
                             ("kids", "kids"), ("director", "director")):
            root = data / folder
            if not root.exists():
                continue
            for meta in root.glob(pattern.get(kind, "**/meta.json")):
                try:
                    m = json.loads(meta.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                files = sorted(str(p) for p in meta.parent.iterdir() if p.suffix.lower() in MEDIA - {".json"})
                items.append({"kind": kind, "dir": str(meta.parent), "mtime": meta.stat().st_mtime,
                              "title": m.get("title") or m.get("prompt") or m.get("series") or meta.parent.name,
                              "model": m.get("model"), "seconds": m.get("generation_seconds") or m.get("seconds"),
                              "files": files})
        return sorted(items, key=lambda x: -x["mtime"])[:limit]

    @app.get("/api/media", dependencies=guarded)
    def media(path: str):
        p = Path(path).resolve()
        if data not in p.parents or p.suffix.lower() not in MEDIA or not p.is_file():
            raise HTTPException(403, "Forbidden")
        return FileResponse(p, media_type=mimetypes.guess_type(p.name)[0] or "application/octet-stream",
                            filename=p.name)

    app.mount("/voice", create_voice_app(settings))
    if WEB_DIR.exists():
        app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app


def serve() -> None:
    import uvicorn
    settings = load_settings()
    if settings.host not in ("127.0.0.1", "localhost", "::1") and not settings.token:
        raise SystemExit("Refusing to listen on a network address without AINA_TOKEN. "
                         "Set AINA_TOKEN to a long random secret first.")
    shutil.which("ffmpeg") or print("WARNING: ffmpeg not found.")
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)


if __name__ == "__main__":
    serve()
