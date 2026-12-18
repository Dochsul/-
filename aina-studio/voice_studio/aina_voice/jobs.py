"""Generation queue. One worker by default: a single GPU runs one model at a time."""

from __future__ import annotations

import os
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Callable


class JobQueue:
    def __init__(self, workers: int | None = None):
        self._pool = ThreadPoolExecutor(max_workers=workers or int(os.environ.get("AINA_WORKERS", "1")),
                                        thread_name_prefix="aina-gen")
        self._futures: dict[str, Future] = {}

    def submit(self, fn: Callable[[str], object]) -> str:
        """fn receives the job id (also used as the generation id in history)."""
        job_id = uuid.uuid4().hex[:12]
        self._futures[job_id] = self._pool.submit(fn, job_id)
        return job_id

    def state(self, job_id: str) -> str | None:
        f = self._futures.get(job_id)
        if f is None:
            return None
        if f.running():
            return "running"
        if not f.done():
            return "queued"
        return "error" if f.exception() else "done"

    def wait(self, job_id: str, timeout: float | None = None):
        return self._futures[job_id].result(timeout)
