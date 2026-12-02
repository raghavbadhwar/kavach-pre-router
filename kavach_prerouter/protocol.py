"""Validation and reversible transformations for the supported OpenAI wire shapes."""

import base64
import binascii
from collections.abc import AsyncIterator, Callable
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
_FUNCTION_TYPE = re.compile("function")
_JSON_LITERAL = re.compile(r'"(?:[^"\\]|\\.)*"')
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


def _loads(value, *, number_transform=None):
    def reject_constant(_):
        raise ValueError("nonfinite number")

    def read_number(literal, convert):
        if number_transform is not None and number_transform(literal) != literal:
            raise ValueError("protected numeric literal")
        return convert(literal)

    return json.loads(
        value, object_pairs_hook=_object_pairs, parse_constant=reject_constant,
        parse_int=lambda literal: read_number(literal, int),
        parse_float=lambda literal: read_number(literal, float),
    )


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
        parsed = _loads(value, number_transform=transform if outbound else None)
    except (ValueError, RecursionError):
        raise (_invalid() if outbound else _upstream()) from None
    if arguments and not isinstance(parsed, dict):
        raise _invalid() if outbound else _upstream()
    mapped_text = {}

    def track(text):
        if text not in mapped_text:
            mapped_text[text] = transform(text)
        return mapped_text[text]

    if _json(parsed, track, outbound=outbound) == parsed:
        return value

    def replacement(match):
        literal = match.group()
        original = json.loads(literal)
        mapped = mapped_text[original]
        return literal if mapped == original else json.dumps(mapped, ensure_ascii=False)

    return _JSON_LITERAL.sub(replacement, value)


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
            metadata = ("annotations", "logprobs") if responses and role == "assistant" else ()
            _shape(part, ("type", "text"), metadata)
            if any(part[field] != [] for field in metadata if field in part):
                raise _invalid()
            parts.append({**part, "text": _text(part["text"], transform)})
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
            content = message["content"]
            sanitized["content"] = (
                _serialized(content, transform, outbound=True) if isinstance(content, str)
                else _content(content, role, transform, resolve_file)
            )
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


def _response_item_metadata(item, transform):
    metadata = {}
    if "id" in item:
        metadata["id"] = _symbol(item["id"], transform)
    if "status" in item:
        if item["status"] not in ("in_progress", "completed", "incomplete"):
            raise _invalid()
        metadata["status"] = item["status"]
    return metadata


def _responses_input(value, transform, resolve_file):
    if isinstance(value, str):
        return transform(value)
    items = []
    for item in _array(value):
        if not isinstance(item, dict):
            raise _invalid()
        kind = item.get("type", "message")
        if kind == "message":
            _shape(item, ("role", "content"), ("type", "id", "status"))
            role = item["role"]
            if role not in ("system", "developer", "user", "assistant"):
                raise _invalid()
            if role != "assistant" and ("id" in item or "status" in item):
                raise _invalid()
            items.append({
                **item,
                **_response_item_metadata(item, transform),
                "content": _content(item["content"], role, transform, resolve_file, responses=True),
            })
        elif kind == "function_call":
            _shape(item, ("type", "call_id", "name", "arguments"), ("id", "status"))
            mapped = {
                **item,
                **_response_item_metadata(item, transform),
                "call_id": _symbol(item["call_id"], transform),
                "name": _symbol(item["name"], transform, _TOOL),
                "arguments": _serialized(item["arguments"], transform, outbound=True, arguments=True),
            }
            items.append(mapped)
        elif kind == "function_call_output":
            _shape(item, ("type", "call_id", "output"), ("id", "status"))
            content = item["output"]
            items.append({
                **item,
                **_response_item_metadata(item, transform),
                "call_id": _symbol(item["call_id"], transform),
                "output": (
                    _serialized(content, transform, outbound=True) if isinstance(content, str)
                    else _content(content, "user", transform, resolve_file, responses=True)
                ),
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
    def outbound_text(value):
        try:
            value.encode("utf-8")
        except UnicodeError:
            raise _invalid() from None
        return mask(value)

    common = ("stream", "temperature", "top_p", "tools", "tool_choice", "parallel_tool_calls", "store")
    if path == CHAT:
        _shape(payload, ("model", "messages"), (*common, "max_tokens", "max_completion_tokens", "n", "response_format", "stream_options"))
        output = {"messages": _chat_messages(payload["messages"], outbound_text, resolve_file)}
        if "response_format" in payload:
            output["response_format"] = _response_format(payload["response_format"], outbound_text, responses=False)
        if "stream_options" in payload:
            options = _shape(payload["stream_options"], ("include_usage",))
            if payload.get("stream") is not True or type(options["include_usage"]) is not bool:
                raise _invalid()
            output["stream_options"] = options.copy()
    elif path == RESPONSES:
        _shape(payload, ("model", "input"), (*common, "instructions", "text", "max_output_tokens"))
        output = {"input": _responses_input(payload["input"], outbound_text, resolve_file)}
        if "instructions" in payload:
            output["instructions"] = _text(payload["instructions"], outbound_text)
        if "text" in payload:
            text = _shape(payload["text"], ("format",))
            output["text"] = {"format": _response_format(text["format"], outbound_text, responses=True)}
    elif path == EMBEDDINGS:
        _shape(payload, ("model", "input"), ("dimensions", "encoding_format"))
        value = payload["input"]
        output = {"input": outbound_text(value) if isinstance(value, str) else [
            _text(item, outbound_text) for item in _array(value)
        ]}
        if "encoding_format" in payload:
            if payload["encoding_format"] not in ("float", "base64"):
                raise _invalid()
            output["encoding_format"] = payload["encoding_format"]
    else:
        raise _invalid()
    output["model"] = _symbol(payload["model"], outbound_text)
    _settings(payload, output)
    if "tools" in payload:
        output["tools"] = _tools(payload["tools"], outbound_text, responses=path == RESPONSES)
    if "tool_choice" in payload:
        output["tool_choice"] = _tool_choice(payload["tool_choice"], outbound_text, responses=path == RESPONSES)
    return output


def _restore_tree(value, restore, depth=0):
    if depth > 32:
        raise _upstream()
    if isinstance(value, dict):
        result = {}
        function = value.get("type") == "function_call" or (
            isinstance(value.get("name"), str) and value.keys() <= {"name", "arguments"}
        )
        for key, item in value.items():
            restored_key = restore(key)
            if restored_key in result:
                raise _upstream()
            if key == "arguments" and function:
                result[restored_key] = _serialized(item, restore, outbound=False, arguments=True)
            elif key == "output" and value.get("type") == "function_call_output" and isinstance(item, str):
                result[restored_key] = _serialized(item, restore, outbound=False)
            else:
                result[restored_key] = _restore_tree(item, restore, depth + 1)
        return result
    if isinstance(value, list):
        return [_restore_tree(item, restore, depth + 1) for item in value]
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


def _valid_chat_tools(message):
    if message.get("function_call") is not None:
        return False
    calls = message.get("tool_calls")
    if calls is None:
        return True
    if not isinstance(calls, list):
        return False
    identifiers = set()
    for call in calls:
        if not isinstance(call, dict) or call.keys() != {"id", "type", "function"} or call["type"] != "function":
            return False
        identifier, function = call["id"], call["function"]
        if not isinstance(identifier, str) or not _SYMBOL.fullmatch(identifier) or identifier in identifiers:
            return False
        identifiers.add(identifier)
        if not isinstance(function, dict) or function.keys() != {"name", "arguments"}:
            return False
        if not isinstance(function["name"], str) or not _TOOL.fullmatch(function["name"]):
            return False
    return True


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
            not isinstance(choice, dict) or not isinstance(choice.get("message"), dict)
            or not _valid_chat_tools(choice["message"]) for choice in choices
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


_PLACEHOLDER_PREFIX = "<KAVACH_"
_HEX_PREFIX = re.compile(r"[0-9a-f]{0,32}\Z")
_MAX_STREAM_EVENT = 1_000_000


class _TextChunks:
    def __init__(self, restore):
        self.restore = restore
        self.pending = ""

    def feed(self, text):
        if not isinstance(text, str):
            raise _upstream()
        combined = self.pending + text
        tail_index = combined.rfind("<")
        self.pending = ""
        if tail_index >= 0:
            tail = combined[tail_index:]
            if _PLACEHOLDER_PREFIX.startswith(tail) or (
                tail.startswith(_PLACEHOLDER_PREFIX) and
                _HEX_PREFIX.fullmatch(tail[len(_PLACEHOLDER_PREFIX):])
            ):
                self.pending = tail
                combined = combined[:tail_index]
        return self.restore(combined)

    def finish(self):
        if self.pending.startswith(_PLACEHOLDER_PREFIX):
            raise _upstream()
        pending, self.pending = self.pending, ""
        return self.restore(pending)


class _Arguments:
    def __init__(self):
        self.chunks = []
        self.length = 0

    def add(self, fragment):
        if not isinstance(fragment, str) or self.length + len(fragment) > _MAX_STREAM_EVENT:
            raise _upstream()
        self.chunks.append(fragment)
        self.length += len(fragment)

    def finish(self, restore):
        return _serialized("".join(self.chunks), restore, outbound=False, arguments=True)


def _index(value):
    if type(value) is not int or not 0 <= value <= 10_000:
        raise _upstream()
    return value


class _ChatTool:
    def __init__(self):
        self.metadata = {}
        self.arguments = _Arguments()

    def add(self, delta):
        if not delta.keys() <= {"index", "id", "type", "function"}:
            raise _upstream()
        self.remember("id", delta.get("id"), _SYMBOL)
        self.remember("type", delta.get("type"), _FUNCTION_TYPE)
        function = delta.get("function")
        if function is None:
            return
        if not isinstance(function, dict) or not function.keys() <= {"name", "arguments"}:
            raise _upstream()
        self.remember("name", function.get("name"), _TOOL)
        if function.get("arguments") is not None:
            self.arguments.add(function["arguments"])

    def remember(self, key, value, pattern):
        if value is None:
            return
        if not isinstance(value, str) or not pattern.fullmatch(value):
            raise _upstream()
        if self.metadata.setdefault(key, value) != value:
            raise _upstream()

    def finish(self, index, restore):
        if self.metadata.keys() != {"id", "type", "name"}:
            raise _upstream()
        return {
            "index": index, "id": self.metadata["id"], "type": self.metadata["type"],
            "function": {
                "name": self.metadata["name"],
                "arguments": self.arguments.finish(restore),
            },
        }


class _ChatChunks:
    def __init__(self, restore):
        self.restore = restore
        self.text = {}
        self.tools = {}

    def transform(self, frame):
        choices = frame.get("choices")
        if not isinstance(choices, list):
            raise _upstream()
        output = []
        finishes = []
        for choice in choices:
            if not isinstance(choice, dict) or not isinstance(choice.get("delta"), dict):
                raise _upstream()
            index = _index(choice.get("index"))
            source = choice["delta"]
            if source.get("function_call") is not None:
                raise _upstream()
            delta = _restore_tree({key: item for key, item in source.items()
                                   if key not in ("content", "refusal", "tool_calls")}, self.restore)
            for field in ("content", "refusal"):
                value = source.get(field)
                if value is not None:
                    key = (index, field)
                    if key not in self.text:
                        self.text[key] = _TextChunks(self.restore)
                    delta[field] = self.text[key].feed(value)
                elif field in source:
                    delta[field] = None

            if source.get("tool_calls") is not None:
                self.collect_tools(index, source["tool_calls"])
            metadata = _restore_tree(
                {key: item for key, item in choice.items() if key != "delta"}, self.restore
            )
            if choice.get("finish_reason") is not None:
                for field in ("content", "refusal"):
                    pending = self.text.pop((index, field), None)
                    if pending and (tail := pending.finish()):
                        delta[field] = (delta.get(field) or "") + tail
                tool_group = self.tools.pop(index, {})
                if tool_group:
                    indices = sorted(tool_group)
                    if indices != list(range(len(indices))):
                        raise _upstream()
                    calls = [tool_group[number].finish(number, self.restore) for number in indices]
                    if len({call["id"] for call in calls}) != len(calls):
                        raise _upstream()
                    delta["tool_calls"] = calls
                    # SDKs may finalize the previous call as soon as a new
                    # index appears. Emit complete calls before the finish.
                    finishes.append({**metadata, "delta": {}})
                    metadata["finish_reason"] = None
            output.append({**metadata, "delta": delta})
        envelope = _restore_tree({key: item for key, item in frame.items() if key != "choices"}, self.restore)
        yield {**envelope, "choices": output}
        if finishes:
            yield {**envelope, "choices": finishes}

    def collect_tools(self, index, source):
        if not isinstance(source, list):
            raise _upstream()
        if not source:
            return
        tools = self.tools.setdefault(index, {})
        seen = set()
        for delta in source:
            if not isinstance(delta, dict):
                raise _upstream()
            number = _index(delta.get("index"))
            if number in seen:
                raise _upstream()
            seen.add(number)
            if number not in tools:
                tools[number] = _ChatTool()
            tools[number].add(delta)


_RESPONSE_TEXT_FIELDS = {"response.output_text": "text", "response.refusal": "refusal"}
_RESPONSE_PASSTHROUGH = {
    "response.created", "response.in_progress", "response.queued",
    "response.output_item.added", "response.output_item.done",
    "response.content_part.added", "response.content_part.done",
}


class _ResponsesChunks:
    def __init__(self, restore):
        self.restore = restore
        self.text = {}
        self.arguments = {}
        self.sequence = 0
        self.finished = False

    def transform(self, frame):
        event = frame.get("type")
        if self.finished or not isinstance(event, str):
            raise _upstream()
        stem, _, state = event.rpartition(".")
        if stem in _RESPONSE_TEXT_FIELDS and state in ("delta", "done"):
            yield from self.transform_text(frame, stem, state)
        elif stem == "response.function_call_arguments" and state in ("delta", "done"):
            yield from self.transform_arguments(frame, stem, state)
        elif event in _RESPONSE_PASSTHROUGH:
            yield self.map_frame(frame)
        elif event in ("response.completed", "response.incomplete"):
            if self.arguments or any(buffer.pending for buffer in self.text.values()):
                raise _upstream()
            response = restore_response(RESPONSES, frame.get("response"), self.restore)
            yield {**self.map_frame(frame, ("response",)), "response": response}
            self.finished = True
        else:
            raise _upstream()

    def transform_text(self, frame, stem, state):
        key = (stem, _index(frame.get("output_index")), _index(frame.get("content_index")))
        if state == "delta":
            if key not in self.text:
                self.text[key] = _TextChunks(self.restore)
            delta = self.text[key].feed(frame.get("delta"))
            yield {**self.map_frame(frame, ("delta",)), "delta": delta}
            return
        field = _RESPONSE_TEXT_FIELDS[stem]
        if not isinstance(frame.get(field), str):
            raise _upstream()
        mapped = self.map_frame(frame)
        pending = self.text.pop(key, None)
        if pending and (tail := pending.finish()):
            yield {**{key: item for key, item in mapped.items() if key != field}, "type": stem + ".delta", "delta": tail}
        yield mapped

    def transform_arguments(self, frame, stem, state):
        key = _index(frame.get("output_index"))
        if state == "delta":
            if key not in self.arguments:
                self.arguments[key] = _Arguments()
            self.arguments[key].add(frame.get("delta"))
            return
        actual = _serialized(frame.get("arguments"), self.restore, outbound=False, arguments=True)
        mapped = self.map_frame(frame, ("arguments",))
        pending = self.arguments.pop(key, None)
        if pending:
            from_deltas = pending.finish(self.restore)
            if _loads(from_deltas) != _loads(actual):
                raise _upstream()
            yield {**mapped, "type": stem + ".delta", "delta": actual}
        yield {**mapped, "arguments": actual}

    def map_frame(self, frame, omit=()):
        selected = {key: item for key, item in frame.items() if key not in omit}
        item = selected.get("item")
        if (
            selected.get("type") == "response.output_item.added"
            and isinstance(item, dict) and item.get("type") == "function_call"
            and item.get("arguments") == ""
        ):
            selected["item"] = {key: value for key, value in item.items() if key != "arguments"}
            mapped = _restore_tree(selected, self.restore)
            mapped["item"]["arguments"] = ""
            return mapped
        return _restore_tree(selected, self.restore)


async def _events(lines):
    name = None
    data = []
    length = 0
    async for line in lines:
        if not line:
            if data:
                yield name, "\n".join(data)
            name, data, length = None, [], 0
            continue
        field, _, value = line.partition(":")
        value = value.removeprefix(" ")
        if field == "data":
            length += len(value)
            if length > _MAX_STREAM_EVENT:
                raise _upstream()
            data.append(value)
        elif field == "event":
            name = value
    if data:
        raise _upstream()


def _sse(payload, *, event=None):
    data = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    prefix = f"event: {event}\n" if event else ""
    return f"{prefix}data: {data}\n\n".encode()


async def stream_response(path: str, lines: AsyncIterator[str], restore: TextTransform, *, validate=None) -> AsyncIterator[bytes]:
    """Restore SSE without releasing partial placeholders or function-argument JSON."""
    if path not in (CHAT, RESPONSES):
        raise _upstream()
    chat = _ChatChunks(restore) if path == CHAT else None
    responses = _ResponsesChunks(restore) if path == RESPONSES else None
    async for name, data in _events(lines):
        if data == "[DONE]":
            if chat and not chat.tools and not chat.text:
                yield b"data: [DONE]\n\n"
                return
            if responses and responses.finished:
                return
            raise _upstream()
        try:
            frame = _loads(data)
        except (ValueError, RecursionError):
            raise _upstream() from None
        if not isinstance(frame, dict):
            raise _upstream()
        if chat:
            if name not in (None, "message"):
                raise _upstream()
            for restored in chat.transform(frame):
                if validate is not None:
                    validate(restored)
                yield _sse(restored)
        else:
            if name not in (None, "message", frame.get("type")):
                raise _upstream()
            for restored in responses.transform(frame):
                if validate is not None:
                    validate(restored)
                restored["sequence_number"] = responses.sequence
                responses.sequence += 1
                yield _sse(restored, event=restored["type"])
    if chat or not responses.finished:
        raise _upstream()
