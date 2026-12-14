"""Conversational privacy route shared by SDK, CLI, document and agent clients."""

import hashlib
import json
import os
import re
import time

import httpx

from . import assist_context, protocol, substitutions
from .assist_policy import AssistPolicy
from .codex_privacy import MAX_PROMPT_BYTES, PROMPT_INSTRUCTIONS, check_reply, declaration_spans, mask_prompt
from .connected_provider import ConnectedProvider
from .egress_guard import check_egress
from .errors import GatewayError
from .json_input import strict_loads
from .observability import audit_event
from .privacy_decider import require_safe_context
from .receipts import ReceiptSigner
from .review import Wire, json_bytes
from .security import assert_active

MODEL = "kavach-private"
DOCUMENT = "/internal/v1/assist/document"
REVIEWS = "/internal/v1/assist/reviews"
# A pending operation must be remasked after detector semantics change.
# Keep this version separate from the namespace for existing privacy corrections.
_REVIEW_MASKING_VERSION = 10
_TOOL_PARAMETERS = {"type": "object", "properties": {"value": {"type": "string"}},
                    "required": ["value"], "additionalProperties": False}


def _invalid():
    raise GatewayError(400, "invalid_assist_request")


def _tool_name(tool, allowed):
    if (type(tool) is not dict or set(tool) != {"type", "function"} or tool["type"] != "function"
            or type(tool["function"]) is not dict or set(tool["function"]) != {"name", "parameters"}
            or tool["function"]["parameters"] != _TOOL_PARAMETERS
            or tool["function"]["name"] not in allowed):
        raise GatewayError(403, "tool_not_allowed")
    return tool["function"]["name"]


def _tool_call(call, names, protect):
    if (type(call) is not dict or set(call) != {"id", "type", "function"} or call["type"] != "function"
            or type(call["id"]) is not str or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", call["id"])):
        _invalid()
    function = call["function"]
    if (type(function) is not dict or set(function) != {"name", "arguments"}
            or function["name"] not in names or type(function["arguments"]) is not str):
        _invalid()
    args = strict_loads(function["arguments"])
    if type(args) is not dict or set(args) != {"value"} or type(args["value"]) is not str:
        _invalid()
    arguments = json.dumps({"value": protect(args["value"])}, ensure_ascii=False)
    return {"type": "function", "function": {"name": function["name"], "arguments": arguments}}


def _messages(path, body):
    chat = path == protocol.CHAT
    key = "messages" if chat else "input"
    if (path not in (protocol.CHAT, protocol.RESPONSES)
            or body.keys() - {"model", key, "stream", "store", "tools"}
            or body.get("model") != MODEL or type(body.get("stream", False)) is not bool
            or body.get("store", False) is not False):
        _invalid()
    items = body.get(key)
    if not chat and isinstance(items, str):
        items = [{"role": "user", "content": items}]
    if not isinstance(items, list) or not 1 <= len(items) <= 24:
        _invalid()
    return items


def _text(content):
    if isinstance(content, list) and len(content) == 1:
        part = content[0]
        if type(part) is dict and set(part) == {"type", "text"} and part["type"] in ("text", "input_text"):
            content = part["text"]
    if type(content) is not str or not content.strip():
        _invalid()
    return content


def _prepare(scope, policy, vault, release, path, body, document, ner):
    cloud = scope.policy == "CLOUD_ALLOWED"
    items = _messages(path, body)
    sources = [_text(item.get("content")) for item in items if type(item) is dict and item.get("role") == "user"]
    if document:
        sources.append(document[0])
    context = assist_context.Context(policy, vault, scope, sources, ner)
    policy = context.policy
    tools = body.get("tools", [])
    if type(tools) is not list or len(tools) > 16:
        _invalid()
    if tools and (path != protocol.CHAT or body.get("stream") or policy.ordered_reply or "reveal" in scope.capabilities):
        raise GatewayError(403, "tool_not_allowed")
    names = [_tool_name(tool, policy.tools) for tool in tools]
    if len(set(names)) != len(names):
        _invalid()
    total = 0

    def protect(text, *, csv=False):
        nonlocal total
        total += len(text.encode("utf-8"))
        if total > MAX_PROMPT_BYTES:
            raise GatewayError(413, "assist_request_too_large")
        spans = context.spans(text, cloud)
        masked = mask_prompt(scope, release, text, [], vault, csv_source=csv,
                             extra_spans=spans, allow_history=True, submitted_terms=context.field_values)
        if cloud:
            policy.verify_cloud_text(masked)
        return masked

    messages = [{"role": "system", "content": PROMPT_INSTRUCTIONS}]
    pending = None
    for index, item in enumerate(items):
        if type(item) is not dict:
            _invalid()
        role = item.get("role")
        if pending is not None:
            if (set(item) != {"role", "tool_call_id", "content"} or role != "tool"
                    or item["tool_call_id"] != pending["original"]):
                _invalid()
            messages.append({"role": role, "tool_call_id": pending["wire"], "content": protect(_text(item["content"]))})
            pending = None
        elif role == "assistant" and "tool_calls" in item:
            if (not names or set(item) - {"role", "content", "tool_calls"} or item.get("content") is not None
                    or type(item["tool_calls"]) is not list or len(item["tool_calls"]) != 1):
                _invalid()
            original = item["tool_calls"][0]
            call = _tool_call(original, names, protect)
            call["id"] = f"call_{index}"
            pending = {"original": original["id"], "wire": call["id"]}
            messages.append({"role": role, "content": None, "tool_calls": [call]})
        else:
            if set(item) != {"role", "content"} or role not in ("user", "assistant", "system", "developer"):
                _invalid()
            text = _text(item["content"])
            if cloud and role == "assistant":
                # Only the exact checked reply to this prefix may return to the same provider.
                policy.check_hold(text)
                total += len(text.encode("utf-8"))
                if total > MAX_PROMPT_BYTES:
                    raise GatewayError(413, "assist_request_too_large")
                content = vault.assistant_history(scope, release, messages, text)
                policy.check_hold(content)
            elif document is None:
                content = protect(text)
            else:
                source, csv = document
                content = protect(text) + "\n\n" + protect(source, csv=csv)
            messages.append({"role": role, "content": content})
    if pending is not None or messages[-1]["role"] not in ("user", "tool"):
        _invalid()
    payload = {"model": policy.model if cloud else policy.local_model, "messages": messages}
    if tools:
        payload["tools"] = [{"type": "function", "function": {"name": name, "parameters": _TOOL_PARAMETERS}}
                            for name in names]
    context.commit(scope, vault)
    return payload, names, policy


def _answer(scope, path, release, outbound, names, reply, vault, policy, ner, aliases, reply_terms=()):
    """Discard upstream metadata. Only checked content can appear in an SDK response."""
    assert_active(scope)
    choices = reply["choices"]
    if not isinstance(choices, list) or len(choices) != 1:
        _invalid()
    choice = choices[0]
    message = choice["message"]
    if message["role"] != "assistant":
        _invalid()
    sent = json.dumps(outbound["messages"][1:], ensure_ascii=False)

    def protected_terms(text):
        return policy.private_terms + reply_terms + assist_context.generated_fields(text, policy)

    reason = choice["finish_reason"]
    if reason == "tool_calls":
        calls = message["tool_calls"]
        if not names or message.get("content") is not None or not isinstance(calls, list) or len(calls) != 1:
            _invalid()
        def checked_argument(value):
            if len(value.encode("utf-8")) > MAX_PROMPT_BYTES:
                _invalid()
            value = substitutions.decode(value, aliases)
            return check_reply(scope, release, sent, value, vault, private_terms=protected_terms(value), ner=ner)["answer"]

        # Some OpenRouter routes include the stream index in a complete
        # response. Only one call is permitted, so only integer zero is valid.
        upstream = calls[0]
        if isinstance(upstream, dict) and "index" in upstream:
            if type(upstream["index"]) is not int or upstream["index"] != 0:
                _invalid()
            upstream = {k: v for k, v in upstream.items() if k != "index"}
        call = _tool_call(upstream, names, checked_argument)
        call["id"] = "call_" + os.urandom(12).hex()
        result = {"role": "assistant", "content": None, "tool_calls": [call]}
        verification = {"state": "masked"}
        checked_bytes = json_bytes(call["function"])
    elif reason == "stop" and not message.get("tool_calls"):
        text = message["content"]
        if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_PROMPT_BYTES:
            _invalid()
        text = substitutions.decode(text, aliases)
        details = substitutions.fidelity(sent, text, policy.ordered_reply)
        def remember(displayed, masked):
            vault.assistant_history(scope, release, outbound["messages"], displayed, masked=masked)

        checked, masked = check_reply(
            scope, release, sent, text, vault, private_terms=protected_terms(text), ner=ner, include_masked=True,
            remember=remember if scope.policy == "CLOUD_ALLOWED" and path != REVIEWS else None,
        )
        checked_bytes = masked.encode("utf-8")
        result = {"role": "assistant", "content": checked["answer"]}
        verification = {**checked["kavach_verification"], "placeholders": details}
    else:
        _invalid()
    uid = os.urandom(16).hex()
    metadata = {"model": MODEL, "kavach_verification": verification}
    if path in (protocol.CHAT, REVIEWS):
        return {**metadata, "object": "chat.completion", "created": int(time.time()), "id": "chatcmpl-" + uid,
                "choices": [{"index": 0, "message": result, "finish_reason": reason}]}, checked_bytes
    part = {"type": "output_text", "text": result["content"], "annotations": []}
    return {**metadata, "object": "response", "id": "resp_" + uid, "created_at": int(time.time()),
            "status": "completed", "output": [{"id": "msg_" + uid, "role": "assistant",
                                              "type": "message", "status": "completed", "content": [part]}]}, checked_bytes


def _request_detector(detector):
    """Reuse one deterministic prediction within this call, never across requests."""
    if getattr(detector, "source_context", False) is not True:
        return detector
    previous = None
    spans = ()

    def detect(text):
        nonlocal previous, spans
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        if digest != previous:
            spans = tuple(detector(text))
            previous = digest
        return spans

    detect.source_context = True
    return detect


class Assistant:
    def __init__(self, filename, sender, vault, offload):
        self.policy = AssistPolicy.load(filename)
        self.signer = ReceiptSigner(vault.review_key())
        self.ner = None
        directory = os.getenv("KAVACH_ASSIST_NER_DIR")
        if self.policy.ner:
            from .local_ner import load_ner
            if not directory:
                raise GatewayError(500, "local_ner_unavailable")
            self.ner = load_ner(directory, self.policy.ner)
            if self.policy.gliner_dir:
                from .selective_ner import supplement
                self.ner = supplement(self.ner, self.policy.gliner_dir)
        self.cloud = ConnectedProvider.from_env() if self.policy.cloud_apps else None
        if self.policy.cloud_apps and (self.cloud is None or self.cloud.model != self.policy.model
                                       or self.cloud.provider != self.policy.provider):
            raise GatewayError(500, "assist_provider_mismatch")
        seconds = self.policy.detection_cache_seconds
        self.input_cache = assist_context.DetectionCache(min(seconds, vault.ttl)) if seconds else None
        self.sender = sender
        self.vault = vault
        self.offload = offload

    def hold(self, scope, queue, version, model, prompt, document=None, sensitive_values=None):
        """One immutable task. Free-form content cannot enter the automatic route."""
        self.policy.require_review_route(scope)
        if model != MODEL or not isinstance(prompt, str) or not prompt.strip():
            _invalid()
        release = os.urandom(16).hex()

        parts = [(prompt, False)]
        if document:
            parts.append(document)
        sources = [source for source, _ in parts]
        text = "\n\n".join(sources)
        if len(text.encode("utf-8")) > MAX_PROMPT_BYTES:
            raise GatewayError(413, "assist_request_too_large")
        declared = declaration_spans(sources, [] if sensitive_values is None else sensitive_values)
        context = assist_context.Context(self.policy, self.vault, scope, sources, self.ner)
        submitted_terms = sorted(context.field_values.union(sensitive_values or ()))
        masked_parts = []
        for (source, csv), spans in zip(parts, declared):
            spans.extend(context.spans(source, True, reviewed=True))
            masked_parts.append(mask_prompt(scope, release, source, [], self.vault, csv_source=csv,
                                            extra_spans=spans, submitted_terms=submitted_terms))
        masked = "\n\n".join(masked_parts)
        if len(masked.encode("utf-8")) > MAX_PROMPT_BYTES:
            raise GatewayError(413, "assist_request_too_large")
        context.commit(scope, self.vault)
        operation = {"path": REVIEWS, "model": self.cloud.model, "task_id": release, "actor": scope.actor,
                     "masked_prompt": masked, "policy": self.policy.digest,
                     "masking_version": _REVIEW_MASKING_VERSION}
        # Keep declarations inside the encrypted source, outside the proposal
        # and its metadata. They apply to generated text for this release only.
        source = {"text": text, "sensitive_values": submitted_terms}
        return queue.hold(scope, operation=operation, source=source,
                          destination=self.cloud.destination, policy_version=version)

    def _check_review(self, operation):
        if (operation.get("masking_version") != _REVIEW_MASKING_VERSION
                or operation["path"] != REVIEWS or operation["policy"] != self.policy.digest
                or operation["model"] != self.cloud.model):
            raise GatewayError(409, "review_policy_stale")

    def _review_payload(self, operation):
        return {"model": self.cloud.model, "messages": [
            {"role": "system", "content": PROMPT_INSTRUCTIONS},
            {"role": "user", "content": operation["masked_prompt"]},
        ]}

    def proposal(self, scope, operation):
        self.policy.require_review_route(scope, "review")
        self._check_review(operation)
        payload = self._review_payload(operation)
        if self.policy.semantic_aliases:
            payload, _ = substitutions.encode(payload, scope, operation["task_id"], self.vault)
        content = self.cloud.serialize(payload)
        terms = self.policy.private_terms
        if self.policy.context_memory:
            namespace = assist_context.namespace(scope, self.policy, operation["actor"])
            terms += self.vault.assistant_terms(scope, namespace)
        check_egress(content, terms)
        return Wire("application/json", content)

    async def dispatch_review(self, scope, queue, version, identifier, approval):
        await self.offload(self.policy.require_review_route, scope)
        operation, source, wire = await self.offload(
            queue.consume, scope, identifier, approval["version"], approval["sha256"],
            version, self.cloud.destination, {self.cloud.model}, self._check_review,
        )
        payload = self._review_payload(operation)
        release = operation["task_id"]
        await self.offload(self.vault.validate_tokens, scope, operation["masked_prompt"], release_id=release)
        context = await self.offload(assist_context.Context, self.policy, self.vault, scope, (), self.ner)
        return await self._dispatch(scope, REVIEWS, release, payload, [], context.policy, ner=self.ner,
                                    approved=wire.content, reply_terms=tuple(source["sensitive_values"]))

    async def run(self, scope, path, body, *, document=None):
        await self.offload(self.policy.authorize, scope)
        # Stable across a conversation, disjoint across actors, destinations and policy changes.
        release = f"assist/{scope.actor}/{scope.policy}/{self.policy.digest}"
        ner = _request_detector(self.ner)
        source_ner = self.input_cache.bind(scope, ner) if self.input_cache else ner
        try:
            payload, names, policy = await self.offload(
                _prepare, scope, self.policy, self.vault, release, path, body, document, source_ner,
            )
        except (ValueError, TypeError, RecursionError):
            _invalid()
        return await self._dispatch(scope, path, release, payload, names, policy, ner=ner)

    async def _dispatch(self, scope, path, release, payload, names, policy, *, ner, approved=None, reply_terms=()):
        if self.policy.decider:
            context = [{"role": item["role"], "content": item.get("content") or
                        json.dumps(item["tool_calls"], ensure_ascii=False)} for item in payload["messages"][1:]]
            await require_safe_context(self.sender, scope, context, threshold=policy.decider_threshold)
        outbound, aliases = payload, None
        if policy.semantic_aliases or (policy.local_semantic_aliases and scope.policy == "ONPREM_ONLY"):
            outbound, aliases = await self.offload(
                substitutions.encode, payload, scope, release, self.vault, only_with_tokens=not policy.semantic_aliases,
            )
        if scope.policy == "CLOUD_ALLOWED":
            destination = self.cloud.destination
            request_bytes = self.cloud.serialize(outbound) if approved is None else approved
            audit_event("dispatch", "attempt", route=path)
            try:
                reply = await self.cloud.chat(scope, outbound, lambda: self.policy.authorize(scope),
                                              approved=request_bytes, private_terms=policy.private_terms)
            except GatewayError:
                audit_event("dispatch", "failed", route=path)
                raise
            audit_event("dispatch", "success", route=path)
        else:
            destination = self.sender.destination("local") + protocol.CHAT
            request_bytes = json_bytes({**outbound, "stream": False})
            response = await self.sender.request(scope, "POST", protocol.CHAT,
                                                 content=request_bytes, content_type="application/json",
                                                 stream=True, check_policy=lambda: self.policy.authorize(scope))
            try:
                data = bytearray()
                async for chunk in response.aiter_bytes(chunk_size=65536):
                    if len(data) + len(chunk) > 2 * 1024 * 1024:
                        raise GatewayError(502, "invalid_assist_response")
                    data.extend(chunk)
                reply = strict_loads(data.decode("utf-8"))
            except (ValueError, RecursionError, httpx.HTTPError):
                raise GatewayError(502, "invalid_assist_response") from None
            finally:
                await response.aclose()
        await self.offload(self.policy.authorize, scope)
        try:
            result, checked_bytes = await self.offload(
                _answer, scope, path, release, payload, names, reply, self.vault, policy, ner, aliases, reply_terms,
            )
            result["kavach_verification"]["receipt"] = self.signer.issue(
                scope=[scope.realm, scope.tenant, scope.matter, scope.session, scope.application,
                       scope.actor, scope.policy, scope.domain, scope.task],
                route=path, policy_digest=policy.digest, destination=destination,
                request_bytes=request_bytes, reply_bytes=checked_bytes, state="masked",
            )
            return result
        except GatewayError as error:
            if error.status in (401, 403, 503) or error.status == 502:
                raise
        except (ValueError, TypeError, RecursionError, AttributeError, KeyError, IndexError):
            pass
        raise GatewayError(502, "invalid_assist_response")
