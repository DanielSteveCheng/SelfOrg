"""Background jobs for slow work (Claude calls, calendar/Canvas syncs).

A route submits a function and returns the job id at once; the UI polls GET /jobs/{id}.
The function returns a JSON-able value (the job's result). Errors become the job's `error`.
"""

from __future__ import annotations

import secrets
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from collections.abc import Callable

KEEP = 200  # finished jobs remembered (oldest are forgotten first)


@dataclass
class Job:
    id: str
    kind: str
    label: str = ""
    status: str = "running"  # running | done | error
    result: Any = None
    error: str | None = None
    started: datetime = field(default_factory=datetime.now)
    finished: datetime | None = None
    extra: Any = None  # server-side only (e.g. the parsed syllabus Plan), never sent to the UI

    def to_json(self) -> dict:
        return {"id": self.id, "kind": self.kind, "label": self.label, "status": self.status,
                "result": self.result, "error": self.error,
                "started": self.started.isoformat(timespec="seconds"),
                "finished": self.finished.isoformat(timespec="seconds") if self.finished else None}


class Jobs:
    def __init__(self, workers: int = 4):
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="selforg-job")
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def submit(self, kind: str, fn: Callable[[Job], Any], label: str = "") -> Job:
        """Run fn(job) in the background. fn may set job.extra; it returns the result."""
        job = Job(secrets.token_hex(8), kind, label)
        with self._lock:
            self._jobs[job.id] = job
            self._prune()
        self._pool.submit(self._run, job, fn)
        return job

    def _run(self, job: Job, fn: Callable[[Job], Any]) -> None:
        try:
            job.result = fn(job)
            job.status = "done"
        except Exception as err:  # every failure must reach the UI
            job.error = str(err) or type(err).__name__
            job.status = "error"
            if not isinstance(err, (OSError, RuntimeError, ValueError)):
                traceback.print_exc()
        finally:
            job.finished = datetime.now()

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def list(self, kind: str | None = None) -> list[Job]:
        jobs = [j for j in self._jobs.values() if kind is None or j.kind == kind]
        return sorted(jobs, key=lambda j: j.started, reverse=True)

    def wait(self, job_id: str, timeout: float = 10) -> Job:
        """For tests: block until a job finishes."""
        import time
        end = time.monotonic() + timeout
        job = self._jobs[job_id]
        while job.status == "running" and time.monotonic() < end:
            time.sleep(0.01)
        return job

    def _prune(self) -> None:
        done = [j for j in self._jobs.values() if j.status != "running"]
        for job in sorted(done, key=lambda j: j.started)[:max(0, len(done) - KEEP)]:
            self._jobs.pop(job.id, None)

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
