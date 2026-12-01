"""HTTP entry points and composition for the privacy gateway."""

import json
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse, StreamingResponse
from starlette.types import ASGIApp, Receive, Scope as ASGIScope, Send

from . import documents, protocol, qualification, structural_packs, verified_stream
from .admission import Admission, AdmissionMiddleware, SLOT_DIRECTORY_ENV
from .adviser import advise
from .errors import GatewayError
from .task_result import projected_answer, verified_reply
from .observability import audit_event, register_health
from .policy import Policy, ReviewRequired
from .review import ReviewQueue
from .revocations import Revocations
from .security import TOKEN_PREFIX, Sender, Vault, assert_active, authenticate, require_capability
from .stream_resources import ProviderStreamingResponse, close_provider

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


def required_request_values(data):
    """Collect explicit industry IDs across data before any provider field is built."""
    values = set()

    def visit(node, depth):
        if depth > 64:
            raise GatewayError(400, "invalid_request")
        if isinstance(node, dict):
            for label, value in node.items():
                if structural_packs.protected_field(label):
                    values.add(structural_packs.validated_value(value))
                else:
                    visit(value, depth + 1)
        elif isinstance(node, list):
            for item in node:
                visit(item, depth + 1)
        elif isinstance(node, str):
            if node.lstrip().startswith(("{", "[")):
                try:
                    parsed = json.loads(node, object_pairs_hook=unique_object, parse_constant=reject_constant)
                except (ValueError, RecursionError):
                    pass
                else:
                    visit(parsed, depth + 1)
                    return
            values.update(structural_packs.required_values(node))

    for field in ("messages", "input", "instructions"):
        visit(data.get(field), 0)
    return frozenset(values)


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


class ResponsePolicy:
    """Apply cache and error policy directly to ASGI frames, including streams."""

    def __init__(self, app: ASGIApp, qualified: bool):
        self.app = app
        self.qualified = qualified

    async def __call__(self, scope: ASGIScope, receive: Receive, send: Send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def send_checked(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                if self.qualified:
                    MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        try:
            if scope.get("query_string"):
                raise GatewayError(400, "unsupported_query")
            await self.app(scope, receive, send_checked)
            return
        except GatewayError as error:
            status, code = error.status, error.code
        except Exception:
            status, code = 500, "internal_error"
        if started:
            # A partial stream cannot take a second header frame. Aborting the
            # transport lets the client detect truncation without logging input.
            raise RuntimeError("Gateway response interrupted")
        response = JSONResponse(error_body(code), status_code=status, headers={"Cache-Control": "no-store"})
        await response(scope, receive, send)


def create_app() -> FastAPI:
    profile = os.getenv("KAVACH_PROFILE", "high-assurance")
    if profile not in {"high-assurance", "structural"}:
        raise RuntimeError("Use KAVACH_PROFILE=high-assurance or structural.")
    qualified = profile == "high-assurance"
    signing_key = read_key("KAVACH_GATEWAY_SIGNING_KEY_FILE")
    storage_key = read_key("KAVACH_STORAGE_KEY_FILE")
    if signing_key == storage_key:
        raise RuntimeError("Use separate signing and storage key files.")
    models = frozenset(os.getenv("KAVACH_MODELS", "kavach-echo").split(","))
    if not all(SAFE_MODEL.fullmatch(model) for model in models):
        raise RuntimeError("KAVACH_MODELS contains an invalid model identifier.")
    policy, review, revocations = None, None, None
    if qualified:
        policy = Policy.from_env()
        ledger_path = os.getenv("KAVACH_REVOCATION_DB")
        if not ledger_path:
            raise RuntimeError("Initialize and configure KAVACH_REVOCATION_DB.")
        revocations = Revocations(Path(ledger_path))
    vault = Vault(Path(os.getenv("KAVACH_DB", "kavach-data/vault.db")), storage_key,
                  ttl=int(os.getenv("KAVACH_TTL_SECONDS", "1800")), revocations=revocations)
    if qualified:
        review = ReviewQueue(
            Path(os.getenv("KAVACH_REVIEW_DB", str(vault.path.with_suffix(".reviews.sqlite")))),
            vault.review_key(), int(os.getenv("KAVACH_REVIEW_TTL_SECONDS", "900")),
        )
    slot_directory = os.getenv(SLOT_DIRECTORY_ENV)
    admission = Admission(
        max_in_flight=int(os.getenv("KAVACH_MAX_IN_FLIGHT", "16")),
        workers=int(os.getenv("KAVACH_BLOCKING_WORKERS", "4")),
        shared_slots=Path(slot_directory) if slot_directory else None,
    )
    sender = Sender(
        os.getenv("KAVACH_LOCAL_URL", "http://127.0.0.1:3917"),
        external_url=os.getenv("KAVACH_SYNTHETIC_EXTERNAL_URL"),
        ollama_url=os.getenv("KAVACH_OLLAMA_URL"),
        decider_url=os.getenv("KAVACH_DECIDER_URL"),
        read_timeout=float(os.getenv("KAVACH_PROVIDER_READ_TIMEOUT_SECONDS", "15")),
    )

    @asynccontextmanager
    async def lifetime(_app):
        try:
            yield
        finally:
            try:
                await sender.aclose()
            finally:
                if revocations is not None:
                    revocations.close()

    app = FastAPI(lifespan=lifetime, docs_url=None, redoc_url=None, openapi_url=None)

    app.add_middleware(ResponsePolicy, qualified=qualified)

    @app.exception_handler(GatewayError)
    async def gateway_error(request, error):
        if request.url.path.startswith("/internal/v1/reviews/"):
            audit_event("review", "unknown" if error.status == 404 else "denied")
        return JSONResponse(error_body(error.code), status_code=error.status)

    def scope_for(request: Request):
        scope = authenticate(signing_key, request.headers.get("authorization"), revocations)
        if qualified and not scope.qualified:
            raise GatewayError(403, "qualified_credential_required")
        if not qualified and scope.qualified:
            raise GatewayError(403, "credential_profile_mismatch")
        return scope

    app.add_middleware(AdmissionMiddleware, admission=admission)

    def policy_ready():
        if not qualified:
            return True
        revocations.assert_current()
        return Policy.from_env().version == policy.version

    def diagnostic_operator(request):
        scope = scope_for(request)
        require_capability(scope, "operate")
        return scope

    register_health(app, vault, policy_ready, diagnostic_operator, sender, models)

    def restore_for(scope):
        if not qualified:
            return lambda text: vault.restore(scope, text)
        if "reveal" not in scope.capabilities:
            return lambda text: text
        return lambda text: vault.restore(scope, text) if TOKEN_PREFIX in text else text

    async def model_reply(scope, path, response, stream, *, expected=None):
        restore = restore_for(scope)
        if not stream:
            def restored_response():
                if qualified:
                    assert_active(scope)
                result = protocol.restore_response(path, safe_json(response), restore)
                if qualified and path in {protocol.CHAT, protocol.RESPONSES}:
                    return verified_reply(result, path, scope.task, expected, restore)
                return result

            try:
                return await admission.offload(restored_response)
            finally:
                await close_provider(response)
        if not response.headers.get("content-type", "").lower().startswith("text/event-stream"):
            await close_provider(response)
            raise GatewayError(502, "invalid_provider_stream")

        async def events():
            try:
                async for block in protocol.stream_response(path, response.aiter_lines(), restore):
                    if qualified:
                        await admission.offload(assert_active, scope)
                    yield block
            except Exception:
                body = json.dumps(error_body("invalid_provider_stream"), separators=(",", ":"))
                yield f"event: error\ndata: {body}\n\n".encode("utf-8")
        return ProviderStreamingResponse(events(), response)

    def file_binding(scope):
        return qualification.file_qualification(scope, policy.version, sender.destination("local"))

    async def hold(scope, operation, source):
        item = await admission.offload(
            review.hold, scope, operation=operation, source=source,
            destination=sender.destination("local"), policy_version=policy.version,
        )
        return JSONResponse(item, status_code=202, headers={"Cache-Control": "no-store"})

    async def qualified_send(scope, operation, source, wire):
        path = operation["path"]
        if path == "/v1/files":
            return await documents.deliver_qualified_upload(
                scope, vault, sender, operation, source, wire, file_binding(scope),
            )
        requested_stream = operation.get("stream") is True
        expected = projected_answer(scope.task, wire, path)
        model_stream = requested_stream and expected is None
        if path in {protocol.CHAT, protocol.RESPONSES}:
            if (json.loads(wire.content).get("stream") is True) != model_stream:
                raise GatewayError(409, "review_stream_mode_stale")
        response = await sender.request(scope, "POST", path, content=wire.content,
                                        content_type=wire.content_type, stream=model_stream)
        reply = await model_reply(scope, path, response, model_stream, expected=expected)
        if model_stream:
            reply.headers["X-Kavach-Verification"] = "unverified-stream"
        elif requested_stream and path in {protocol.CHAT, protocol.RESPONSES}:
            return await buffered_reply(scope, path, reply)
        return reply

    async def buffered_reply(scope, path, reply):
        frames = verified_stream.frames(path, reply)
        state = reply["kavach_verification"]["state"].replace("_", "-")
        await admission.offload(assert_active, scope)

        async def events():
            try:
                async for frame in verified_stream.active_frames(
                    frames, lambda: admission.offload(assert_active, scope),
                ):
                    yield frame
            except GatewayError as error:
                body = json.dumps(error_body(error.code), separators=(",", ":"))
                yield f"event: error\ndata: {body}\n\n".encode("utf-8")

        return StreamingResponse(events(), media_type="text/event-stream", headers={
            "Cache-Control": "no-store", "X-Kavach-Verification": f"buffered-{state}",
        })

    def prepare_qualified_request(scope, path, payload):
        require_capability(scope, "submit")
        binding = file_binding(scope)
        operation, source, files, context = qualification.model_source(
            path, payload, lambda file_id: documents.resolve_file(scope, file_id, vault, qualification=binding),
        )
        if source is not None:
            try:
                return operation, source, qualification.model_wire(operation, source, files, scope, vault, policy)
            except ReviewRequired:
                pass
        if context is not None:
            source = json.dumps(context, ensure_ascii=False)
        return operation, source, None

    def prepare_structural_request(scope, path, payload):
        protected = required_request_values(payload)
        outbound = protocol.prepare(
            path, payload, lambda text: vault.mask(scope, text, required_values=protected),
            lambda file_id: documents.resolve_file(scope, file_id, vault),
        )
        if protected and structural_packs.exact_spans(json.dumps(outbound, ensure_ascii=False), protected):
            raise GatewayError(422, "unverified_protected_value")
        return outbound

    async def model_request(request: Request):
        scope = scope_for(request)
        path = request.url.path
        payload = await read_json(request)
        model = payload.get("model")
        if not isinstance(model, str) or model not in models:
            raise GatewayError(400, "unsupported_model")
        if qualified:
            operation, source, wire = await admission.offload(prepare_qualified_request, scope, path, payload)
            if wire is None:
                return await hold(scope, operation, {"text": source})
            return await qualified_send(scope, operation, None, wire)

        outbound = await admission.offload(prepare_structural_request, scope, path, payload)
        stream = outbound.get("stream") is True
        response = await sender.request(scope, "POST", path, json=outbound, stream=stream)
        return await model_reply(scope, path, response, stream)

    for path in JSON_ROUTES:
        app.add_api_route(path, model_request, methods=["POST"])

    @app.get("/v1/models")
    async def list_models(request: Request):
        scope = scope_for(request)
        if qualified:
            require_capability(scope, "submit")
            return {"object": "list", "data": [
                {"id": model, "object": "model", "created": 0, "owned_by": "kavach"}
                for model in sorted(models)
            ]}
        response = await sender.request(scope, "GET", "/v1/models")
        result = protocol.restore_response("/v1/models", safe_json(response), lambda value: value)
        return {"object": "list", "data": [entry for entry in result["data"] if entry["id"] in models]}

    @app.post("/v1/files")
    async def upload(request: Request):
        scope = scope_for(request)
        if not qualified:
            return await documents.upload(request, scope, vault, sender)
        require_capability(scope, "submit")
        operation, source = await documents.read_qualified_upload(request, admission.offload)
        try:
            text = await admission.offload(documents.qualification_input, source, scope.domain)
            wire = await admission.offload(qualification.review_wire, operation, text,
                                           scope, vault, policy, documents.document_wire)
        except ReviewRequired:
            return await hold(scope, operation, source)
        except GatewayError as error:
            if error.code == "unsafe_review_edit":
                return await hold(scope, operation, source)
            raise
        return await qualified_send(scope, operation, source, wire)

    @app.get("/v1/files/{file_id}")
    async def file_metadata(request: Request, file_id: str):
        return await documents.retrieve(scope_for(request), file_id, content=False, vault=vault, sender=sender)

    @app.get("/v1/files/{file_id}/content")
    async def file_content(request: Request, file_id: str):
        return await documents.retrieve(scope_for(request), file_id, content=True, vault=vault, sender=sender)

    @app.post("/internal/v1/advice")
    async def advice(request: Request):
        scope = scope_for(request)
        if not scope.adviser:
            raise GatewayError(403, "adviser_forbidden")
        payload = await read_json(request)
        if qualified:
            require_capability(scope, "submit")
            if (scope.domain, scope.task) not in policy.enabled:
                raise GatewayError(403, "task_disabled")
            if payload.get("backend") == "synthetic-external":
                raise GatewayError(403, "external_forbidden")
        return await advise(scope, payload, sender)

    def review_scope(request, capability):
        if not qualified:
            raise GatewayError(404, "review_unavailable")
        scope = scope_for(request)
        require_capability(scope, capability)
        return scope

    async def review_data(request, fields):
        payload = await read_json(request)
        if payload.keys() != fields or type(payload.get("version")) is not int:
            raise GatewayError(400, "invalid_review_request")
        return payload

    @app.get("/internal/v1/reviews/{review_id}")
    async def inspect_review(request: Request, review_id: str):
        scope = review_scope(request, "review")
        return await admission.offload(review.inspect, scope, review_id)

    @app.put("/internal/v1/reviews/{review_id}")
    async def stage_review(request: Request, review_id: str):
        scope = review_scope(request, "review")
        payload = await review_data(request, {"version", "text"})
        text = payload["text"]
        if not isinstance(text, str) or not 1 <= len(text) <= 65536:
            raise GatewayError(400, "invalid_review_request")
        return await admission.offload(
            review.stage, scope, review_id, payload["version"], policy.version,
            lambda operation: qualification.review_wire(
                operation, text, scope, vault, policy, documents.document_wire),
        )

    @app.post("/internal/v1/reviews/{review_id}/approve")
    async def approve_review(request: Request, review_id: str):
        scope = review_scope(request, "review")
        payload = await review_data(request, {"version", "sha256"})
        return await admission.offload(review.approve, scope, review_id, payload["version"],
                                       payload["sha256"], policy.version)

    @app.post("/internal/v1/reviews/{review_id}/dispatch")
    async def dispatch_review(request: Request, review_id: str):
        scope = review_scope(request, "submit")
        payload = await review_data(request, {"version", "sha256"})
        operation, source, wire = await admission.offload(
            review.consume, scope, review_id, payload["version"], payload["sha256"],
            policy.version, sender.destination("local"), models,
        )
        try:
            return await qualified_send(scope, operation, source, wire)
        except GatewayError:
            audit_event("review", "failed", route=operation["path"])
            raise

    return app
