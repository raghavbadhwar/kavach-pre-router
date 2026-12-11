"""Conversational privacy route shared by SDK, CLI, document and agent clients."""

import json
import os
import re
import time

import httpx

from . import protocol
from .assist_policy import AssistPolicy
from .codex_privacy import MAX_PROMPT_BYTES, PROMPT_INSTRUCTIONS, check_reply, mask_prompt
from .connected_provider import ConnectedProvider
from .errors import GatewayError
from .json_input import strict_loads
from .observability import audit_event
from .privacy_decider import require_safe_context
from .review import Wire
from .security import assert_active

MODEL = "kavach-private"
DOCUMENT = "/internal/v1/assist/document"
REVIEWS = "/internal/v1/assist/reviews"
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


def _prepare(scope, policy, vault, release, path, body, document):
    cloud = scope.policy == "CLOUD_ALLOWED"
    items = _messages(path, body)
    tools = body.get("tools", [])
    if type(tools) is not list or len(tools) > 16:
        _invalid()
    if tools and (path != protocol.CHAT or body.get("stream") or "reveal" in scope.capabilities):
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
        spans = policy.spans(text, cloud)
        masked = mask_prompt(scope, release, text, [], vault, csv_source=csv,
                             extra_spans=spans, allow_history=True)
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
    return payload, names


def _answer(scope, path, release, outbound, names, reply, vault, policy):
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
    reason = choice["finish_reason"]
    if reason == "tool_calls":
        calls = message["tool_calls"]
        if not names or message.get("content") is not None or not isinstance(calls, list) or len(calls) != 1:
            _invalid()
        def checked_argument(value):
            if len(value.encode("utf-8")) > MAX_PROMPT_BYTES:
                _invalid()
            return check_reply(scope, release, sent, value, vault, private_terms=policy.private_terms)["answer"]

        call = _tool_call(calls[0], names, checked_argument)
        call["id"] = "call_" + os.urandom(12).hex()
        result = {"role": "assistant", "content": None, "tool_calls": [call]}
        verification = {"state": "masked"}
    elif reason == "stop" and not message.get("tool_calls"):
        text = message["content"]
        if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_PROMPT_BYTES:
            _invalid()
        def remember(displayed, masked):
            vault.assistant_history(scope, release, outbound["messages"], displayed, masked=masked)

        checked = check_reply(scope, release, sent, text, vault, private_terms=policy.private_terms,
                              remember=remember if scope.policy == "CLOUD_ALLOWED" and path != REVIEWS else None)
        result = {"role": "assistant", "content": checked["answer"]}
        verification = checked["kavach_verification"]
    else:
        _invalid()
    uid = os.urandom(16).hex()
    metadata = {"model": MODEL, "kavach_verification": verification}
    if path in (protocol.CHAT, REVIEWS):
        return {**metadata, "object": "chat.completion", "created": int(time.time()), "id": "chatcmpl-" + uid,
                "choices": [{"index": 0, "message": result, "finish_reason": reason}]}
    part = {"type": "output_text", "text": result["content"], "annotations": []}
    return {**metadata, "object": "response", "id": "resp_" + uid, "created_at": int(time.time()),
            "status": "completed", "output": [{"id": "msg_" + uid, "role": "assistant",
                                              "type": "message", "status": "completed", "content": [part]}]}


class Assistant:
    def __init__(self, filename, sender, vault, offload):
        self.policy = AssistPolicy.load(filename)
        self.cloud = ConnectedProvider.from_env() if self.policy.cloud_apps else None
        if self.policy.cloud_apps and (self.cloud is None or self.cloud.model != self.policy.model
                                       or self.cloud.provider != self.policy.provider):
            raise GatewayError(500, "assist_provider_mismatch")
        self.sender = sender
        self.vault = vault
        self.offload = offload

    def hold(self, scope, queue, version, model, prompt, document=None, sensitive_values=None):
        """One immutable task. Free-form content cannot enter the automatic route."""
        self.policy.require_review_route(scope)
        if model != MODEL or not isinstance(prompt, str) or not prompt.strip():
            _invalid()
        release = os.urandom(16).hex()

        def protect(text, csv=False, values=None):
            return mask_prompt(scope, release, text, values if values is not None else [], self.vault,
                               csv_source=csv, extra_spans=self.policy.spans(text, True, reviewed=True))

        text = prompt
        if document:
            text += "\n\n" + document[0]
        if len(text.encode("utf-8")) > MAX_PROMPT_BYTES:
            raise GatewayError(413, "assist_request_too_large")
        masked = protect(prompt, values=sensitive_values)
        if document:
            masked += "\n\n" + protect(*document)
        if len(masked.encode("utf-8")) > MAX_PROMPT_BYTES:
            raise GatewayError(413, "assist_request_too_large")
        operation = {"path": REVIEWS, "model": self.cloud.model, "task_id": release,
                     "masked_prompt": masked, "policy": self.policy.digest}
        return queue.hold(scope, operation=operation, source={"text": text},
                          destination=self.cloud.destination, policy_version=version)

    def _review_payload(self, operation):
        if (operation["path"] != REVIEWS or operation["policy"] != self.policy.digest
                or operation["model"] != self.cloud.model):
            raise GatewayError(409, "review_policy_stale")
        return {"model": self.cloud.model, "messages": [
            {"role": "system", "content": PROMPT_INSTRUCTIONS},
            {"role": "user", "content": operation["masked_prompt"]},
        ]}

    def proposal(self, scope, operation):
        self.policy.require_review_route(scope, "review")
        return Wire("application/json", self.cloud.serialize(self._review_payload(operation)))

    async def dispatch_review(self, scope, queue, version, identifier, approval):
        await self.offload(self.policy.require_review_route, scope)
        operation, _, wire = await self.offload(
            queue.consume, scope, identifier, approval["version"], approval["sha256"],
            version, self.cloud.destination, {self.cloud.model},
        )
        payload = self._review_payload(operation)
        release = operation["task_id"]
        await self.offload(self.vault.validate_tokens, scope, operation["masked_prompt"], release_id=release)
        return await self._dispatch(scope, REVIEWS, release, payload, [], approved=wire.content)

    async def run(self, scope, path, body, *, document=None):
        await self.offload(self.policy.authorize, scope)
        # Stable across a conversation, disjoint across actors, destinations and policy changes.
        release = f"assist/{scope.actor}/{scope.policy}/{self.policy.digest}"
        try:
            payload, names = await self.offload(_prepare, scope, self.policy, self.vault, release, path, body, document)
        except (ValueError, TypeError, RecursionError):
            _invalid()
        return await self._dispatch(scope, path, release, payload, names)

    async def _dispatch(self, scope, path, release, payload, names, *, approved=None):
        if self.policy.decider:
            context = [{"role": item["role"], "content": item.get("content") or
                        json.dumps(item["tool_calls"], ensure_ascii=False)} for item in payload["messages"][1:]]
            await require_safe_context(self.sender, scope, context)
        if scope.policy == "CLOUD_ALLOWED":
            audit_event("dispatch", "attempt", route=path)
            try:
                reply = await self.cloud.chat(scope, payload, lambda: self.policy.authorize(scope), approved=approved)
            except GatewayError:
                audit_event("dispatch", "failed", route=path)
                raise
            audit_event("dispatch", "success", route=path)
        else:
            response = await self.sender.request(scope, "POST", protocol.CHAT, json={**payload, "stream": False},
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
            return await self.offload(_answer, scope, path, release, payload, names, reply, self.vault, self.policy)
        except GatewayError as error:
            if error.status in (401, 403, 503) or error.status == 502:
                raise
        except (ValueError, TypeError, RecursionError, AttributeError, KeyError, IndexError):
            pass
        raise GatewayError(502, "invalid_assist_response")
