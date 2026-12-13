"""Private, persistent voice profiles.

A profile = cleaned reference recording + metadata + a consent record.
Engines cache their speaker conditioning inside the profile folder
(profile/cache/<engine>.pt) so the voice is reused without re-processing
or re-training.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import audio

MIN_SECONDS = 3.0
RECOMMENDED_SECONDS = (10.0, 30.0)
MAX_SECONDS = 600.0

CONSENT_STATEMENT = (
    "I confirm that this is my own voice, or that I hold the speaker's explicit "
    "permission to clone it, and that it will be used only with that permission."
)


class ProfileError(ValueError):
    pass


@dataclass
class VoiceProfile:
    id: str
    name: str
    language: str
    created_at: str
    reference_seconds: float
    reference_sha256: str
    ref_text: str | None = None
    notes: str = ""
    consent: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    origin: str = "recording"          # "recording" (a real, consenting speaker) | "designed" (synthetic)
    design_prompt: str = ""

    def dir(self, root: Path) -> Path:
        return root / self.id

    def reference_path(self, root: Path) -> Path:
        return root / self.id / "reference.wav"

    def cache_path(self, root: Path, engine_id: str) -> Path:
        d = root / self.id / "cache"
        d.mkdir(parents=True, exist_ok=True)
        return d / f"{engine_id}.pt"


def _slug(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "-", name.strip().lower()).strip("-")
    return s[:32] or "voice"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


class ProfileStore:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        os.chmod(self.root, 0o700)

    def create_designed(self, name: str, audio_path: str | Path, design_prompt: str, language: str,
                        ref_text: str) -> VoiceProfile:
        """Profile for a synthetic voice made from a text description (no real speaker)."""
        prof = self.create(name, audio_path, consent=True, language=language, ref_text=ref_text,
                           denoise=False, notes="synthetic designed voice")
        prof.origin, prof.design_prompt = "designed", design_prompt
        prof.consent = {"given": True, "statement": "Synthetic voice generated from a text description; "
                        "no real person's voice was used.", "at": prof.consent["at"]}
        self._save(prof)
        return prof

    def create(self, name: str, audio_path: str | Path, consent: bool, language: str = "ru",
               ref_text: str | None = None, denoise: bool = True, notes: str = "") -> VoiceProfile:
        if not consent:
            raise ProfileError("Consent is required: confirm the recording is your own voice "
                               "or that the speaker gave explicit permission.")
        src = Path(audio_path)
        if not src.exists():
            raise ProfileError(f"Audio file not found: {src}")
        seconds = audio.duration(src)
        if seconds < MIN_SECONDS:
            raise ProfileError(f"Recording too short ({seconds:.1f}s). Need at least {MIN_SECONDS:.0f}s, "
                               f"ideally {RECOMMENDED_SECONDS[0]:.0f}-{RECOMMENDED_SECONDS[1]:.0f}s.")
        if seconds > MAX_SECONDS:
            raise ProfileError(f"Recording too long ({seconds:.0f}s). Use at most {MAX_SECONDS:.0f}s.")

        pid = f"{_slug(name)}-{uuid.uuid4().hex[:8]}"
        pdir = self.root / pid
        pdir.mkdir(mode=0o700)
        try:
            original = pdir / f"original{src.suffix.lower() or '.audio'}"
            shutil.copy2(src, original)
            os.chmod(original, 0o600)
            ref = pdir / "reference.wav"
            if denoise:
                audio.clean(original, ref, denoise=True, normalize=True)
            else:
                audio.to_wav(original, ref)
            os.chmod(ref, 0o600)

            warnings = []
            if seconds < RECOMMENDED_SECONDS[0]:
                warnings.append(f"Short reference ({seconds:.1f}s): similarity improves with 10-30s of clean speech.")
            profile = VoiceProfile(
                id=pid, name=name.strip(), language=language,
                created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                reference_seconds=round(seconds, 2), reference_sha256=_sha256(ref),
                ref_text=(ref_text or None), notes=notes,
                consent={"given": True, "statement": CONSENT_STATEMENT,
                         "at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
                warnings=warnings,
            )
            self._save(profile)
            return profile
        except Exception:
            shutil.rmtree(pdir, ignore_errors=True)
            raise

    def _save(self, profile: VoiceProfile) -> None:
        meta = self.root / profile.id / "profile.json"
        meta.write_text(json.dumps(asdict(profile), ensure_ascii=False, indent=2), encoding="utf-8")
        os.chmod(meta, 0o600)

    def get(self, profile_id: str) -> VoiceProfile:
        if not re.fullmatch(r"[a-z0-9_-]{1,64}", profile_id or ""):
            raise ProfileError("Invalid profile id")
        meta = self.root / profile_id / "profile.json"
        if not meta.exists():
            raise ProfileError(f"Voice profile not found: {profile_id}")
        return VoiceProfile(**json.loads(meta.read_text(encoding="utf-8")))

    def list(self) -> list[VoiceProfile]:
        out = []
        for meta in sorted(self.root.glob("*/profile.json")):
            out.append(VoiceProfile(**json.loads(meta.read_text(encoding="utf-8"))))
        return out

    def update(self, profile_id: str, **fields) -> VoiceProfile:
        p = self.get(profile_id)
        for k in ("name", "ref_text", "notes", "language"):
            if k in fields and fields[k] is not None:
                setattr(p, k, fields[k])
        if "ref_text" in fields:  # the cached prompt depends on ref_text
            shutil.rmtree(self.root / p.id / "cache", ignore_errors=True)
        self._save(p)
        return p

    def delete(self, profile_id: str) -> None:
        p = self.get(profile_id)
        pdir = self.root / p.id
        # Overwrite audio before unlinking (best effort; SSDs may keep copies).
        for f in pdir.rglob("*"):
            if f.is_file():
                try:
                    size = f.stat().st_size
                    with open(f, "r+b") as fh:
                        fh.write(b"\0" * size)
                except OSError:
                    pass
        shutil.rmtree(pdir)
