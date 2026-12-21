"""Generation history (SQLite, stored in the private data dir)."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS generations (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    engine TEXT,
    profile_id TEXT,
    language TEXT,
    title TEXT,
    text TEXT,
    params TEXT,
    files TEXT,
    seconds REAL,
    elapsed REAL,
    error TEXT
);
"""


class History:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self._lock = threading.Lock()
        with self._conn() as c:
            c.executescript(_SCHEMA)

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def start(self, gen_id: str, kind: str, engine: str | None, profile_id: str | None,
              language: str | None, title: str, text: str, params: dict) -> None:
        with self._lock, self._conn() as c:
            c.execute(
                "INSERT INTO generations (id, created_at, kind, status, engine, profile_id, language, title, text, params)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)",
                (gen_id, datetime.now(timezone.utc).isoformat(timespec="seconds"), kind, "queued", engine,
                 profile_id, language, title, text, json.dumps(params, ensure_ascii=False)),
            )

    def update(self, gen_id: str, **fields) -> None:
        if "files" in fields:
            fields["files"] = json.dumps({k: str(v) for k, v in fields["files"].items()})
        cols = ", ".join(f"{k}=?" for k in fields)
        with self._lock, self._conn() as c:
            c.execute(f"UPDATE generations SET {cols} WHERE id=?", (*fields.values(), gen_id))

    def get(self, gen_id: str) -> dict | None:
        with self._conn() as c:
            row = c.execute("SELECT * FROM generations WHERE id=?", (gen_id,)).fetchone()
        return _row(row) if row else None

    def list(self, limit: int = 100) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM generations ORDER BY created_at DESC, rowid DESC LIMIT ?",
                             (limit,)).fetchall()
        return [_row(r) for r in rows]


def _row(row: sqlite3.Row) -> dict:
    d = dict(row)
    for k in ("params", "files"):
        d[k] = json.loads(d[k]) if d.get(k) else {}
    return d
