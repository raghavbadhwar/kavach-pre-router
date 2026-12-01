"""HTTP entry points and composition for the privacy gateway."""

import json
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from starlette.responses import JSONResponse, StreamingResponse

from . import protocol
from .adviser import advise
from .errors import GatewayError
from .security import Sender, Vault, authenticate

MAX_JSON_BYTES = 2_000_000
SAFE_MODEL = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,100}\Z")
JSON_ROUTES = ("/v1/chat/completions", "/v1/responses", "/v1/embeddings")


def read_key(option: str) -> bytes:
    try:
        path = Path(os.environ[option])
        if os.name == "posix" and path.stat().st_mode & 0o077:
            raise ValueError
        raw = path.read_text(encoding="ascii").strip()
        if re.fullmatch(r"[0-9a-fA-F]{64}", raw) is None:
            raise ValueError
        return bytes.fromhex(raw)
    except (KeyError, OSError, ValueError):
        raise RuntimeError(f"Configure {option} as a private 32-byte hex key file.") from None


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("Duplicate JSON key")
        obj[key] = value
    return obj


def reject_constant(_):
    raise ValueError("Invalid JSON constant")


async def read_json(request: Request) -> dict:
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise GatewayError(415, "expected_json")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_JSON_BYTES:
            raise GatewayError(413, "request_too_large")
        data.extend(chunk)
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=unique_object,
                           parse_constant=reject_constant)
        if not isinstance(value, dict):
            raise ValueError
        return value
    except (ValueError, RecursionError):
        raise GatewayError(400, "invalid_json") from None


def safe_json(response) -> dict:
    try:
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError
        return data
    except (ValueError, RecursionError):
        raise GatewayError(502, "invalid_provider_response") from None


def error_body(code: str) -> dict:
    return {"error": {"message": code.replace("_", " ") + ".", "type": "kavach_error", "code": code}}


def create_app() -> FastAPI:
    signing_key = read_key("KAVACH_GATEWAY_SIGNING_KEY_FILE")
    storage_key = read_key("KAVACH_STORAGE_KEY_FILE")
    if signing_key == storage_key:
        raise RuntimeError("Use separate signing and storage key files.")
    models = frozenset(os.getenv("KAVACH_MODELS", "kavach-echo").split(","))
    if not all(SAFE_MODEL.fullmatch(model) for model in models):
        raise RuntimeError("KAVACH_MODELS contains an invalid model identifier.")
    vault = Vault(Path(os.getenv("KAVACH_DB", "kavach-data/vault.db")), storage_key,
                  ttl=int(os.getenv("KAVACH_TTL_SECONDS", "1800")))
    sender = Sender(
        os.getenv("KAVACH_LOCAL_URL", "http://127.0.0.1:3917"),
        external_url=os.getenv("KAVACH_SYNTHETIC_EXTERNAL_URL"),
        ollama_url=os.getenv("KAVACH_OLLAMA_URL"),
        decider_url=os.getenv("KAVACH_DECIDER_URL"),
    )

    @asynccontextmanager
    async def lifetime(_app):
        try:
            yield
        finally:
            await sender.aclose()

    app = FastAPI(lifespan=lifetime, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def safe_errors(request: Request, call_next):
        if request.url.query:
            return JSONResponse(error_body("unsupported_query"), status_code=400)
        try:
            return await call_next(request)
        except GatewayError as error:
            return JSONResponse(error_body(error.code), status_code=error.status)
        except Exception:
            return JSONResponse(error_body("internal_error"), status_code=500)

    @app.exception_handler(GatewayError)
    async def gateway_error(_request, error):
        return JSONResponse(error_body(error.code), status_code=error.status)

    def scope_for(request: Request):
        return authenticate(signing_key, request.headers.get("authorization"))

    @app.get("/readyz")
    async def ready():
        return {"status": "ready"}

    async def model_request(request: Request):
        scope = scope_for(request)
        path = request.url.path
        payload = await read_json(request)
        model = payload.get("model")
        if not isinstance(model, str) or model not in models:
            raise GatewayError(400, "unsupported_model")
        def resolve_file(file_id):
            from .documents import resolve_file as lookup

            return lookup(scope, file_id, vault)

        outbound = protocol.prepare(
            path, payload, lambda text: vault.mask(scope, text),
            resolve_file,
        )
        stream = outbound.get("stream") is True
        response = await sender.request(scope, "POST", path, json=outbound, stream=stream)
        restore = lambda text: vault.restore(scope, text)
        if not stream:
            return protocol.restore_response(path, safe_json(response), restore)
        if not response.headers.get("content-type", "").lower().startswith("text/event-stream"):
            await response.aclose()
            raise GatewayError(502, "invalid_provider_stream")

        async def events():
            try:
                async for block in protocol.stream_response(path, response.aiter_lines(), restore):
                    yield block
            except Exception:
                body = json.dumps(error_body("invalid_provider_stream"), separators=(",", ":"))
                yield f"event: error\ndata: {body}\n\n".encode("utf-8")
            finally:
                await response.aclose()

        return StreamingResponse(events(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-store"})

    for path in JSON_ROUTES:
        app.add_api_route(path, model_request, methods=["POST"])

    @app.get("/v1/models")
    async def list_models(request: Request):
        scope = scope_for(request)
        response = await sender.request(scope, "GET", "/v1/models")
        result = protocol.restore_response("/v1/models", safe_json(response), lambda value: value)
        return {"object": "list", "data": [entry for entry in result["data"] if entry["id"] in models]}

    @app.post("/v1/files")
    async def upload(request: Request):
        from .documents import upload as upload_document

        return await upload_document(request, scope_for(request), vault, sender)

    @app.get("/v1/files/{file_id}")
    async def file_metadata(request: Request, file_id: str):
        from .documents import retrieve

        return await retrieve(scope_for(request), file_id, content=False, vault=vault, sender=sender)

    @app.get("/v1/files/{file_id}/content")
    async def file_content(request: Request, file_id: str):
        from .documents import retrieve

        return await retrieve(scope_for(request), file_id, content=True, vault=vault, sender=sender)

    @app.post("/internal/v1/advice")
    async def advice(request: Request):
        scope = scope_for(request)
        if not scope.adviser:
            raise GatewayError(403, "adviser_forbidden")
        return await advise(scope, await read_json(request), sender)

    return app
