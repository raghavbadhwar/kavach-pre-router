"""Bound simultaneous HTTP work and blocking calls without blocking readiness."""

import asyncio
from collections.abc import Callable
import os
from pathlib import Path
import stat
from typing import ParamSpec, TypeVar

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

Parameters = ParamSpec("Parameters")
Result = TypeVar("Result")
SLOT_DIRECTORY_ENV = "KAVACH_INTERNAL_ADMISSION_SLOTS"


def initialize_process_slots(directory: Path, limit: int) -> None:
    for index in range(limit):
        path = directory / f"slot-{index}"
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))


class SharedSlots:
    def __init__(self, directory: Path, limit: int):
        from fcntl import flock, LOCK_EX, LOCK_NB

        self._flock = flock
        self._lock_flags = LOCK_EX | LOCK_NB
        metadata = directory.lstat()
        if not stat.S_ISDIR(metadata.st_mode) or metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
            raise ValueError("The shared admission directory must be private and owned by the gateway.")
        self._slots = tuple(directory / f"slot-{index}" for index in range(limit))
        for path in self._slots:
            metadata = path.lstat()
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
                raise ValueError("The gateway admission slots must be private files.")
        self._next = os.getpid() % limit

    def acquire(self) -> int | None:
        for _ in self._slots:
            path = self._slots[self._next]
            self._next = (self._next + 1) % len(self._slots)
            descriptor = os.open(path, os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
            try:
                self._flock(descriptor, self._lock_flags)
            except BlockingIOError:
                os.close(descriptor)
            except BaseException:
                os.close(descriptor)
                raise
            else:
                return descriptor
        return None


class Admission:
    def __init__(self, max_in_flight: int = 16, workers: int = 4, *, shared_slots: Path | None = None):
        if not 1 <= workers <= max_in_flight:
            raise ValueError("Expected at least one bounded worker per application.")
        self._limit = max_in_flight
        self._active = 0
        self._workers = asyncio.BoundedSemaphore(workers)
        self._slots = SharedSlots(shared_slots, max_in_flight) if shared_slots is not None else None

    def try_enter(self) -> int | None:
        if self._slots is not None:
            return self._slots.acquire()
        if self._active >= self._limit:
            return None
        self._active += 1
        return -1

    def leave(self, lease: int) -> None:
        if self._slots is not None:
            # The descriptor, and thus its lock, also closes if a worker exits.
            os.close(lease)
        else:
            self._active -= 1

    async def offload(
        self, operation: Callable[Parameters, Result], /, *args: Parameters.args, **kwargs: Parameters.kwargs,
    ) -> Result:
        await self._workers.acquire()
        job = asyncio.create_task(asyncio.to_thread(operation, *args, **kwargs))
        job.add_done_callback(self._finished)
        return await asyncio.shield(job)

    def _finished(self, job: asyncio.Task) -> None:
        self._workers.release()
        if not job.cancelled():
            job.exception()


class AdmissionMiddleware:
    def __init__(self, app: ASGIApp, admission: Admission):
        self.app = app
        self.admission = admission

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or (scope["method"] == "GET" and scope["path"] == "/readyz"):
            await self.app(scope, receive, send)
            return
        try:
            lease = self.admission.try_enter()
        except OSError:
            response = JSONResponse(
                {"error": {"message": "gateway unavailable.", "type": "kavach_error",
                           "code": "admission_unavailable"}},
                status_code=503,
                headers={"Cache-Control": "no-store"},
            )
            await response(scope, receive, send)
            return
        if lease is None:
            response = JSONResponse(
                {"error": {"message": "gateway busy.", "type": "kavach_error", "code": "gateway_busy"}},
                status_code=429,
                headers={"Retry-After": "1", "Cache-Control": "no-store"},
            )
            await response(scope, receive, send)
            return
        try:
            await self.app(scope, receive, send)
        finally:
            self.admission.leave(lease)
