"""Bound simultaneous HTTP work and blocking calls without blocking readiness."""

import asyncio
from collections.abc import Callable
from typing import ParamSpec, TypeVar

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

Parameters = ParamSpec("Parameters")
Result = TypeVar("Result")


class Admission:
    def __init__(self, max_in_flight: int = 16, workers: int = 4):
        if not 1 <= workers <= max_in_flight:
            raise ValueError("Expected at least one bounded worker per application.")
        self._limit = max_in_flight
        self._active = 0
        self._workers = asyncio.BoundedSemaphore(workers)

    def try_enter(self) -> bool:
        if self._active == self._limit:
            return False
        self._active += 1
        return True

    def leave(self) -> None:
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
        if not self.admission.try_enter():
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
            self.admission.leave()
