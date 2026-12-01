"""Local dependency checks and a deliberately bounded operational audit event."""

import json
import logging
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

from fastapi import Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from .errors import GatewayError


_EVENTS = {
    "dispatch": {"attempt", "success", "failed", "denied"},
    "review": {"held", "staged", "approved", "dispatch", "denied", "unknown", "failed"},
    "diagnostics": {"ready", "degraded"},
}
_ROUTES = frozenset({
    "/v1/chat/completions", "/v1/responses", "/v1/embeddings", "/v1/files",
    "/v1/models", "/api/generate", "/v1/decisions",
})


def audit_event(event, outcome, *, route=None):
    # Bound every variable field. Even denied requests may contain sensitive
    # values in a model name, URL, filename, scope label, or exception message.
    if outcome not in _EVENTS.get(event, ()):
        return
    entry = {"event": event, "outcome": outcome,
             "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds")}
    if route is not None:
        entry["route"] = route if route in _ROUTES else "other"
    logging.getLogger("uvicorn.error").info("kavach.audit %s", json.dumps(entry, separators=(",", ":")))


def vault_ready(path):
    try:
        uri = path.resolve().as_uri() + "?mode=rw"
        with closing(sqlite3.connect(uri, uri=True, timeout=0.25)) as db:
            if not db.execute("SELECT 1 FROM vault_key LIMIT 1").fetchone():
                return False
            db.execute("SELECT identifier FROM entries LIMIT 0")
            db.execute("BEGIN IMMEDIATE")
            db.rollback()
            return True
    except (OSError, sqlite3.Error):
        return False


def register_health(app, vault, policy_ready, authorize_operator, sender, models):
    @app.get("/livez")
    async def live():
        return {"status": "live"}

    async def local_checks():
        try:
            policy_ok = await run_in_threadpool(policy_ready)
        except (OSError, ValueError, RuntimeError, GatewayError):
            policy_ok = False
        return {"vault": await run_in_threadpool(vault_ready, vault.path), "policy": bool(policy_ok)}

    @app.get("/readyz")
    async def ready():
        checks = await local_checks()
        ok = all(checks.values())
        return JSONResponse({"status": "ready" if ok else "degraded", "local": checks,
                             "provider": "unchecked"}, status_code=200 if ok else 503)

    @app.get("/internal/v1/diagnostics")
    async def diagnostics(request: Request):
        scope = authorize_operator(request)
        checks = await local_checks()
        try:
            response = await sender.request(scope, "GET", "/v1/models")
            try:
                data = response.json()
                ids = {entry["id"] for entry in data["data"]}
                checks["provider"] = bool(models & ids)
            finally:
                await response.aclose()
        except (GatewayError, KeyError, TypeError, ValueError):
            checks["provider"] = False
        ok = all(checks.values())
        state = "ready" if ok else "degraded"
        audit_event("diagnostics", state)
        return JSONResponse({"status": state, "components": checks},
                            status_code=200 if ok else 503, headers={"Cache-Control": "no-store"})
