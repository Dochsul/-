"""Paths and settings. All user data lives OUTSIDE the git repository.

Default data dir: ~/.aina-studio (override with AINA_DATA_DIR).
Directories are created with 0700 permissions: only the owner can read them.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _private_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass
    return path


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    host: str
    port: int
    token: str | None
    default_engine: str | None
    chatterbox_dir: str | None
    qwen_model: str

    @property
    def profiles_dir(self) -> Path:
        return _private_dir(self.data_dir / "voice_profiles")

    @property
    def outputs_dir(self) -> Path:
        return _private_dir(self.data_dir / "outputs")

    @property
    def tmp_dir(self) -> Path:
        return _private_dir(self.data_dir / "tmp")

    @property
    def db_path(self) -> Path:
        return self.data_dir / "history.db"

    @property
    def dictionaries_dir(self) -> Path:
        return _private_dir(self.data_dir / "dictionaries")


def load_settings() -> Settings:
    data_dir = Path(os.environ.get("AINA_DATA_DIR", Path.home() / ".aina-studio")).expanduser()
    _private_dir(data_dir)
    return Settings(
        data_dir=data_dir,
        host=os.environ.get("AINA_HOST", "127.0.0.1"),
        port=int(os.environ.get("AINA_PORT", "7860")),
        token=os.environ.get("AINA_TOKEN") or None,
        default_engine=os.environ.get("AINA_TTS_ENGINE") or None,
        chatterbox_dir=os.environ.get("AINA_CHATTERBOX_DIR") or None,
        qwen_model=os.environ.get("AINA_QWEN_MODEL", "Qwen/Qwen3-TTS-12Hz-1.7B-Base"),
    )
