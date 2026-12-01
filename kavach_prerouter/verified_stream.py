"""Emit standard completion events only after checking the complete task answer."""

import json

from . import protocol
from .errors import GatewayError


def _event(value, name=None):
    data = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    prefix = f"event: {name}\n" if name else ""
    return f"{prefix}data: {data}\n\n".encode("utf-8")


def _chat(reply):
    metadata = {
        "id": reply["id"], "model": reply["model"], "created": reply["created"],
        "object": "chat.completion.chunk", "kavach_verification": reply["kavach_verification"],
    }
    choice = reply["choices"][0]
    text = choice["message"]["content"]
    for delta, finish in (
        ({"role": "assistant"}, None), ({"content": text}, None), ({}, "stop"),
    ):
        yield _event({**metadata, "choices": [{
            "index": 0, "delta": delta, "finish_reason": finish,
        }]})
    yield b"data: [DONE]\n\n"


def _responses(reply):
    original = next(item for item in reply["output"] if item["type"] == "message")
    text = original["content"][0]["text"]
    part = {"type": "output_text", "text": text, "annotations": [], "logprobs": []}
    item = {"type": "message", "role": "assistant", "id": original["id"], "status": "completed",
            "content": [part]}
    snapshot = {**reply, "output": [item]}
    anchors = {"item_id": item["id"], "output_index": 0, "content_index": 0}
    events = (
        ("response.created", {"response": {**snapshot, "output": [], "status": "in_progress", "usage": None}}),
        ("response.output_item.added", {"item": {**item, "status": "in_progress", "content": []}, "output_index": 0}),
        ("response.content_part.added", {**anchors, "part": {**part, "text": ""}}),
        ("response.output_text.delta", {**anchors, "delta": text, "logprobs": []}),
        ("response.output_text.done", {**anchors, "text": text, "logprobs": []}),
        ("response.content_part.done", {**anchors, "part": part}),
        ("response.output_item.done", {"item": item, "output_index": 0}),
        ("response.completed", {"response": snapshot}),
    )
    for index, (name, fields) in enumerate(events):
        yield _event({"sequence_number": index, "type": name, **fields}, name)


def frames(path, verified_reply):
    """Build complete checked frames before sending the stream headers."""
    if path not in (protocol.CHAT, protocol.RESPONSES):
        raise GatewayError(500, "unsupported_verified_stream")
    try:
        renderer = _chat if path == protocol.CHAT else _responses
        return tuple(renderer(verified_reply))
    except (KeyError, StopIteration, TypeError, ValueError):
        raise GatewayError(502, "invalid_verified_stream") from None


async def active_frames(prepared, check_active):
    """Recheck the live authority before delivering every buffered frame."""
    for frame in prepared:
        await check_active()
        yield frame
