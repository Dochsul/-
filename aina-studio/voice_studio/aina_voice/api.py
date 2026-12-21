"""HTTP API + web UI.  Run:  python -m aina_voice.cli serve

Security:
- Binds to 127.0.0.1 by default (only this computer).
- To use from iPhone on your home Wi-Fi: set AINA_TOKEN to a long random secret
  and AINA_HOST=0.0.0.0. Every /api call then needs "Authorization: Bearer <token>".
  The server refuses to listen on a non-local address without a token.
"""

from __future__ import annotations

import hmac
import shutil
import uuid
from dataclasses import asdict
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__, hardware
from .config import Settings, load_settings
from .engines import EngineUnavailable, SynthParams, list_engines
from .jobs import JobQueue
from .pipeline import Studio, VoiceSpec
from .profiles import CONSENT_STATEMENT, ProfileError

WEB_DIR = Path(__file__).parent / "web"
MAX_UPLOAD_MB = 100


class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=200_000)
    engine: str | None = None
    profile_id: str | None = None
    language: str = "ru"
    speed: float = Field(1.0, ge=0.5, le=2.0)
    emotion: float = Field(0.5, ge=0.25, le=2.0)
    cfg_weight: float = Field(0.5, ge=0.0, le=1.0)
    temperature: float = Field(0.8, ge=0.05, le=2.0)
    seed: int | None = None
    formats: list[str] = ["wav", "mp3"]
    title: str = "voiceover"


class DialogueRequest(BaseModel):
    script: str = Field(min_length=1, max_length=200_000)
    voices: dict[str, VoiceSpec]
    speaker_params: dict[str, dict] = {}
    language: str = "ru"
    formats: list[str] = ["wav", "mp3"]
    title: str = "dialogue"


class BatchItem(BaseModel):
    title: str
    text: str


class BatchRequest(BaseModel):
    items: list[BatchItem]
    engine: str | None = None
    profile_id: str | None = None
    language: str = "ru"
    speed: float = 1.0
    emotion: float = 0.5
    formats: list[str] = ["wav", "mp3"]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    studio = Studio(settings)
    queue = JobQueue()
    app = FastAPI(title="AINA VOICE STUDIO", version=__version__)

    def auth(request: Request) -> None:
        if not settings.token:
            return
        header = request.headers.get("authorization", "")
        supplied = header[7:] if header.lower().startswith("bearer ") else request.query_params.get("token", "")
        if not hmac.compare_digest(supplied.encode(), settings.token.encode()):
            raise HTTPException(401, "Invalid or missing token")

    guarded = [Depends(auth)]

    @app.exception_handler(ProfileError)
    @app.exception_handler(EngineUnavailable)
    @app.exception_handler(ValueError)
    async def _bad_request(_req, exc):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.get("/api/health")
    def health():
        return {"ok": True, "version": __version__, "auth": bool(settings.token)}

    @app.get("/api/engines", dependencies=guarded)
    def engines():
        return [asdict(e) for e in list_engines()]

    @app.get("/api/hardware", dependencies=guarded)
    def hw():
        return hardware.detect(settings.data_dir)

    # ----- profiles -----
    @app.get("/api/consent-statement")
    def consent_statement():
        return {"statement": CONSENT_STATEMENT}

    @app.get("/api/profiles", dependencies=guarded)
    def profiles():
        return [asdict(p) for p in studio.profiles.list()]

    @app.post("/api/profiles", dependencies=guarded)
    async def create_profile(name: str = Form(...), consent: bool = Form(False), language: str = Form("ru"),
                             ref_text: str = Form(""), denoise: bool = Form(True), notes: str = Form(""),
                             audio_file: UploadFile = File(...)):
        if not consent:
            raise HTTPException(400, "Consent is required to create a voice profile.")
        tmp = settings.tmp_dir / f"upload-{uuid.uuid4().hex}{Path(audio_file.filename or 'a.wav').suffix[:8]}"
        try:
            await _save_upload(audio_file, tmp)
            prof = studio.profiles.create(name, tmp, consent=True, language=language,
                                          ref_text=ref_text or None, denoise=denoise, notes=notes)
        finally:
            tmp.unlink(missing_ok=True)
        return asdict(prof)

    @app.patch("/api/profiles/{profile_id}", dependencies=guarded)
    def update_profile(profile_id: str, body: dict):
        return asdict(studio.profiles.update(profile_id, **{k: body.get(k) for k in
                                                           ("name", "ref_text", "notes", "language") if k in body}))

    @app.delete("/api/profiles/{profile_id}", dependencies=guarded)
    def delete_profile(profile_id: str):
        studio.profiles.delete(profile_id)
        return {"deleted": profile_id}

    @app.get("/api/profiles/{profile_id}/reference", dependencies=guarded)
    def reference(profile_id: str):
        p = studio.profiles.get(profile_id)
        return FileResponse(p.reference_path(settings.profiles_dir), media_type="audio/wav")

    # ----- generation (queued) -----
    @app.post("/api/tts", dependencies=guarded)
    def tts(req: TTSRequest):
        params = SynthParams(language=req.language, speed=req.speed, emotion=req.emotion,
                             cfg_weight=req.cfg_weight, temperature=req.temperature, seed=req.seed)
        voice = VoiceSpec(engine=req.engine, profile_id=req.profile_id)
        job = queue.submit(lambda gid: studio.tts(req.text, voice, params, tuple(req.formats), req.title, gen_id=gid))
        return {"job_id": job, "status": queue.state(job)}

    @app.post("/api/dialogue", dependencies=guarded)
    def dialogue(req: DialogueRequest):
        params = SynthParams(language=req.language)
        job = queue.submit(lambda gid: studio.dialogue(req.script, req.voices, params, tuple(req.formats),
                                                       req.title, speaker_params=req.speaker_params, gen_id=gid))
        return {"job_id": job, "status": queue.state(job)}

    @app.post("/api/batch", dependencies=guarded)
    def batch(req: BatchRequest):
        params = SynthParams(language=req.language, speed=req.speed, emotion=req.emotion)
        voice = VoiceSpec(engine=req.engine, profile_id=req.profile_id)
        jobs = []
        for item in req.items:
            jobs.append(queue.submit(lambda gid, it=item: studio.tts(it.text, voice, params, tuple(req.formats),
                                                                     it.title, gen_id=gid)))
        return {"job_ids": jobs}

    @app.post("/api/enhance", dependencies=guarded)
    async def enhance(audio_file: UploadFile = File(...), denoise: bool = Form(True)):
        tmp = settings.tmp_dir / f"upload-{uuid.uuid4().hex}{Path(audio_file.filename or 'a.wav').suffix[:8]}"
        await _save_upload(audio_file, tmp)
        title = Path(audio_file.filename or "audio").stem + "_enhanced"

        def run(_gid):
            try:
                return studio.enhance(tmp, denoise=denoise, title=title)
            finally:
                tmp.unlink(missing_ok=True)
        job = queue.submit(run)
        return {"job_id": job, "status": queue.state(job)}

    @app.get("/api/jobs/{job_id}", dependencies=guarded)
    def job(job_id: str):
        state = queue.state(job_id)
        if state is None:
            raise HTTPException(404, "Unknown job")
        out = {"job_id": job_id, "status": state}
        if state == "done":
            out["result"] = asdict(queue.wait(job_id))
        elif state == "error":
            try:
                queue.wait(job_id)
            except Exception as exc:  # noqa: BLE001
                out["error"] = str(exc)
        return out

    # ----- history & files -----
    @app.get("/api/history", dependencies=guarded)
    def history(limit: int = 100):
        return studio.history.list(limit)

    @app.get("/api/files/{gen_id}/{fmt}", dependencies=guarded)
    def file(gen_id: str, fmt: str):
        rec = studio.history.get(gen_id)
        if not rec or fmt not in rec["files"]:
            raise HTTPException(404, "File not found")
        path = Path(rec["files"][fmt]).resolve()
        if settings.outputs_dir.resolve() not in path.parents:
            raise HTTPException(403, "Forbidden")
        media = {"mp3": "audio/mpeg", "wav": "audio/wav"}.get(fmt, "application/octet-stream")
        return FileResponse(path, media_type=media, filename=path.name)

    if WEB_DIR.exists():
        app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app


async def _save_upload(upload: UploadFile, dst: Path) -> None:
    size = 0
    with open(dst, "wb") as out:
        while chunk := await upload.read(1 << 20):
            size += len(chunk)
            if size > MAX_UPLOAD_MB * 1024 * 1024:
                out.close()
                dst.unlink(missing_ok=True)
                raise HTTPException(413, f"File larger than {MAX_UPLOAD_MB} MB")
            out.write(chunk)


def serve() -> None:
    import uvicorn
    settings = load_settings()
    if settings.host not in ("127.0.0.1", "localhost", "::1") and not settings.token:
        raise SystemExit("Refusing to listen on a network address without AINA_TOKEN. "
                         "Set AINA_TOKEN to a long random secret first.")
    shutil.which("ffmpeg") or print("WARNING: ffmpeg not found - audio export will fail.")
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)
