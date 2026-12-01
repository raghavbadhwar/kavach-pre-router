"""Validation and reversible transformations for the supported OpenAI wire shapes."""

import base64
import binascii
from collections.abc import Callable
import json
import math
import re
import struct

from .errors import GatewayError


CHAT = "/v1/chat/completions"
RESPONSES = "/v1/responses"
EMBEDDINGS = "/v1/embeddings"
MODELS = "/v1/models"
_SYMBOL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}\Z")
_TOOL = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
TextTransform = Callable[[str], str]


def _invalid():
    return GatewayError(400, "invalid_request")


def _upstream():
    return GatewayError(502, "invalid_upstream")


def _shape(value, required, optional=()):
    if not isinstance(value, dict) or not set(required) <= value.keys() <= set(required) | set(optional):
        raise _invalid()
    return value


def _text(value, transform):
    if not isinstance(value, str):
        raise _invalid()
    return transform(value)


def _symbol(value, transform, pattern=_SYMBOL):
    if not isinstance(value, str) or not pattern.fullmatch(value) or transform(value) != value:
        raise _invalid()
    return value


def _array(value, *, nonempty=True):
    if not isinstance(value, list) or (nonempty and not value):
        raise _invalid()
    return value


def _object_pairs(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError("duplicate key")
        data[key] = value
    return data


def _loads(value):
    def reject_constant(_):
        raise ValueError("nonfinite number")

    return json.loads(value, object_pairs_hook=_object_pairs, parse_constant=reject_constant)


def _json(value, transform, *, outbound, depth=0):
    if depth > 32:
        raise _invalid() if outbound else _upstream()
    if isinstance(value, str):
        return transform(value)
    if isinstance(value, list):
        return [_json(item, transform, outbound=outbound, depth=depth + 1) for item in value]
    if isinstance(value, dict):
        output = {}
        for key, item in value.items():
            replacement = transform(key)
            if replacement in output:
                raise _invalid() if outbound else _upstream()
            output[replacement] = _json(item, transform, outbound=outbound, depth=depth + 1)
        return output
    if type(value) in (int, float):
        if (type(value) is float and not math.isfinite(value)) or (outbound and transform(str(value)) != str(value)):
            raise _invalid() if outbound else _upstream()
        return value
    if value is None or type(value) is bool:
        return value
    raise _invalid() if outbound else _upstream()


def _serialized(value, transform, *, outbound, arguments=False):
    if not isinstance(value, str):
        raise _invalid() if outbound else _upstream()
    if not arguments and not value.lstrip().startswith(("{", "[", '"')):
        return transform(value)
    try:
        parsed = _loads(value)
    except (ValueError, RecursionError):
        raise (_invalid() if outbound else _upstream()) from None
    if arguments and not isinstance(parsed, dict):
        raise _invalid() if outbound else _upstream()
    result = _json(parsed, transform, outbound=outbound)
    if result == parsed:
        return value
    return json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _content(value, role, transform, resolve_file, *, responses=False):
    if isinstance(value, str):
        return transform(value)
    parts = []
    for part in _array(value):
        if not isinstance(part, dict):
            raise _invalid()
        kind = part.get("type")
        expected_text = "output_text" if role == "assistant" else "input_text"
        if kind == (expected_text if responses else "text"):
            _shape(part, ("type", "text"))
            parts.append({"type": kind, "text": _text(part["text"], transform)})
        elif role == "user" and kind == ("input_file" if responses else "file"):
            if responses:
                _shape(part, ("type", "file_id"))
                file_id = _symbol(part["file_id"], transform)
                parts.append({"type": kind, "file_id": resolve_file(file_id)})
            else:
                _shape(part, ("type", "file"))
                file_data = _shape(part["file"], ("file_id",))
                file_id = _symbol(file_data["file_id"], transform)
                parts.append({"type": kind, "file": {"file_id": resolve_file(file_id)}})
        else:
            raise _invalid()
    return parts


def _chat_calls(value, transform):
    output = []
    for call in _array(value):
        _shape(call, ("id", "type", "function"))
        function = _shape(call["function"], ("name", "arguments"))
        if call["type"] != "function":
            raise _invalid()
        output.append({
            "id": _symbol(call["id"], transform),
            "type": "function",
            "function": {
                "name": _symbol(function["name"], transform, _TOOL),
                "arguments": _serialized(function["arguments"], transform, outbound=True, arguments=True),
            },
        })
    return output


def _chat_messages(value, transform, resolve_file):
    messages = []
    for message in _array(value):
        _shape(message, ("role",), ("content", "name", "tool_calls", "tool_call_id"))
        role = message["role"]
        if role not in ("system", "developer", "user", "assistant", "tool"):
            raise _invalid()
        sanitized = {"role": role}
        if "name" in message:
            sanitized["name"] = _symbol(message["name"], transform, _TOOL)
        if role == "tool":
            if "tool_call_id" not in message or "tool_calls" in message or "content" not in message:
                raise _invalid()
            sanitized["tool_call_id"] = _symbol(message["tool_call_id"], transform)
            sanitized["content"] = _serialized(message["content"], transform, outbound=True)
        else:
            if "tool_call_id" in message or ("tool_calls" in message and role != "assistant"):
                raise _invalid()
            if "tool_calls" in message:
                sanitized["tool_calls"] = _chat_calls(message["tool_calls"], transform)
            if message.get("content") is not None:
                sanitized["content"] = _content(message["content"], role, transform, resolve_file)
            elif "tool_calls" in sanitized:
                if "content" in message:
                    sanitized["content"] = None
            else:
                raise _invalid()
        messages.append(sanitized)
    return messages


def _responses_input(value, transform, resolve_file):
    if isinstance(value, str):
        return transform(value)
    items = []
    for item in _array(value):
        if not isinstance(item, dict):
            raise _invalid()
        kind = item.get("type", "message")
        if kind == "message":
            _shape(item, ("role", "content"), ("type",))
            role = item["role"]
            if role not in ("system", "developer", "user", "assistant"):
                raise _invalid()
            items.append({**item, "content": _content(item["content"], role, transform, resolve_file, responses=True)})
        elif kind == "function_call":
            _shape(item, ("type", "call_id", "name", "arguments"), ("id",))
            mapped = {
                **item,
                "call_id": _symbol(item["call_id"], transform),
                "name": _symbol(item["name"], transform, _TOOL),
                "arguments": _serialized(item["arguments"], transform, outbound=True, arguments=True),
            }
            if "id" in mapped:
                mapped["id"] = _symbol(mapped["id"], transform)
            items.append(mapped)
        elif kind == "function_call_output":
            _shape(item, ("type", "call_id", "output"))
            items.append({
                **item,
                "call_id": _symbol(item["call_id"], transform),
                "output": _serialized(item["output"], transform, outbound=True),
            })
        else:
            raise _invalid()
    return items


def _function(value, transform):
    _shape(value, ("name",), ("description", "parameters", "strict"))
    output = {"name": _symbol(value["name"], transform, _TOOL)}
    if "description" in value:
        output["description"] = _text(value["description"], transform)
    if "parameters" in value:
        if not isinstance(value["parameters"], dict):
            raise _invalid()
        output["parameters"] = _json(value["parameters"], transform, outbound=True)
    if "strict" in value:
        if type(value["strict"]) is not bool:
            raise _invalid()
        output["strict"] = value["strict"]
    return output


def _tools(value, transform, *, responses):
    tools = []
    for tool in _array(value, nonempty=False):
        if not isinstance(tool, dict) or tool.get("type") != "function":
            raise _invalid()
        if responses:
            function = {key: item for key, item in tool.items() if key != "type"}
            tools.append({"type": "function", **_function(function, transform)})
        else:
            _shape(tool, ("type", "function"))
            tools.append({"type": "function", "function": _function(tool["function"], transform)})
    return tools


def _tool_choice(value, transform, *, responses):
    if value in ("none", "auto", "required"):
        return value
    if responses:
        _shape(value, ("type", "name"))
        if value["type"] != "function":
            raise _invalid()
        return {"type": "function", "name": _symbol(value["name"], transform, _TOOL)}
    _shape(value, ("type", "function"))
    if value["type"] != "function":
        raise _invalid()
    function = _shape(value["function"], ("name",))
    return {"type": "function", "function": {"name": _symbol(function["name"], transform, _TOOL)}}


def _response_format(value, transform, *, responses):
    if not isinstance(value, dict):
        raise _invalid()
    kind = value.get("type")
    if kind in ("text", "json_object"):
        return _shape(value, ("type",)).copy()
    if kind != "json_schema":
        raise _invalid()
    if responses:
        schema = {key: item for key, item in value.items() if key != "type"}
    else:
        _shape(value, ("type", "json_schema"))
        schema = value["json_schema"]
    _shape(schema, ("name", "schema"), ("description", "strict"))
    specification = _function(
        {("parameters" if key == "schema" else key): item for key, item in schema.items()}, transform
    )
    specification["schema"] = specification.pop("parameters")
    return {"type": kind, **specification} if responses else {"type": kind, "json_schema": specification}


def _settings(payload, output):
    for name in ("stream", "parallel_tool_calls"):
        if name in payload:
            if type(payload[name]) is not bool:
                raise _invalid()
            output[name] = payload[name]
    for name in ("max_tokens", "max_completion_tokens", "max_output_tokens", "dimensions", "n"):
        if name in payload:
            if type(payload[name]) is not int or not 0 < payload[name] <= 2**31 - 1:
                raise _invalid()
            output[name] = payload[name]
    for name, upper in (("temperature", 2), ("top_p", 1)):
        if name in payload:
            value = payload[name]
            if type(value) not in (int, float) or not 0 <= value <= upper:
                raise _invalid()
            output[name] = value
    if "store" in payload:
        if payload["store"] is not False:
            raise _invalid()
        output["store"] = False


def prepare(path: str, payload: dict, mask: TextTransform, resolve_file: TextTransform) -> dict:
    """Construct an outbound object from supported fields, masking caller text."""
    common = ("stream", "temperature", "top_p", "tools", "tool_choice", "parallel_tool_calls", "store")
    if path == CHAT:
        _shape(payload, ("model", "messages"), (*common, "max_tokens", "max_completion_tokens", "n", "response_format", "stream_options"))
        output = {"messages": _chat_messages(payload["messages"], mask, resolve_file)}
        if "response_format" in payload:
            output["response_format"] = _response_format(payload["response_format"], mask, responses=False)
        if "stream_options" in payload:
            options = _shape(payload["stream_options"], ("include_usage",))
            if payload.get("stream") is not True or type(options["include_usage"]) is not bool:
                raise _invalid()
            output["stream_options"] = options.copy()
    elif path == RESPONSES:
        _shape(payload, ("model", "input"), (*common, "instructions", "text", "max_output_tokens"))
        output = {"input": _responses_input(payload["input"], mask, resolve_file)}
        if "instructions" in payload:
            output["instructions"] = _text(payload["instructions"], mask)
        if "text" in payload:
            text = _shape(payload["text"], ("format",))
            output["text"] = {"format": _response_format(text["format"], mask, responses=True)}
    elif path == EMBEDDINGS:
        _shape(payload, ("model", "input"), ("dimensions", "encoding_format"))
        value = payload["input"]
        output = {"input": mask(value) if isinstance(value, str) else [
            _text(item, mask) for item in _array(value)
        ]}
        if "encoding_format" in payload:
            if payload["encoding_format"] not in ("float", "base64"):
                raise _invalid()
            output["encoding_format"] = payload["encoding_format"]
    else:
        raise _invalid()
    output["model"] = _symbol(payload["model"], mask)
    _settings(payload, output)
    if "tools" in payload:
        output["tools"] = _tools(payload["tools"], mask, responses=path == RESPONSES)
    if "tool_choice" in payload:
        output["tool_choice"] = _tool_choice(payload["tool_choice"], mask, responses=path == RESPONSES)
    return output


def _restore_tree(value, restore):
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            restored_key = restore(key)
            if restored_key in result:
                raise _upstream()
            if key == "arguments":
                result[restored_key] = _serialized(item, restore, outbound=False, arguments=True)
            elif key == "output" and value.get("type") == "function_call_output":
                result[restored_key] = _serialized(item, restore, outbound=False)
            else:
                result[restored_key] = _restore_tree(item, restore)
        return result
    if isinstance(value, list):
        return [_restore_tree(item, restore) for item in value]
    return _json(value, restore, outbound=False)


def _vectors(payload):
    vectors = payload.get("data")
    if not isinstance(vectors, list) or not vectors:
        raise _upstream()
    indices = set()
    for row in vectors:
        if not isinstance(row, dict) or type(row.get("index")) is not int or row["index"] in indices:
            raise _upstream()
        indices.add(row["index"])
        vector = row.get("embedding")
        if isinstance(vector, list) and vector and all(
            type(number) in (int, float) and -float("inf") < number < float("inf") for number in vector
        ):
            continue
        if isinstance(vector, str):
            try:
                decoded = base64.b64decode(vector, validate=True)
                if decoded and len(decoded) % 4 == 0 and all(
                    math.isfinite(value) for (value,) in struct.iter_unpack("<f", decoded)
                ):
                    continue
            except (ValueError, binascii.Error):
                pass
        raise _upstream()
    if indices != set(range(len(vectors))):
        raise _upstream()
    return payload


def restore_response(path: str, payload: dict, restore: TextTransform) -> dict:
    """Restore authorized response values without changing provider vectors."""
    if not isinstance(payload, dict):
        raise _upstream()
    if path == EMBEDDINGS:
        return _vectors(payload)
    if path == MODELS:
        models = payload.get("data")
        if not isinstance(models, list) or any(
            not isinstance(model, dict) or not isinstance(model.get("id"), str) for model in models
        ):
            raise _upstream()
        return payload
    if path == CHAT:
        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices or any(
            not isinstance(choice, dict) or not isinstance(choice.get("message"), dict) for choice in choices
        ):
            raise _upstream()
    elif path == RESPONSES:
        if not isinstance(payload.get("output"), list) or any(
            not isinstance(item, dict) for item in payload["output"]
        ):
            raise _upstream()
    else:
        raise _upstream()
    return _restore_tree(payload, restore)
