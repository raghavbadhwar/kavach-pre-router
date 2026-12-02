"""Separate loopback HTTP listener for fictional release fixtures."""

import json
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


@dataclass
class Provider:
    url: str = ""
    requests: list = field(default_factory=list)
    files: dict = field(default_factory=dict)
    forced_text: str | None = None
    unavailable: bool = False
    redirect: str | None = None
    probabilities: tuple = (0.96, 0.03, 0.01)
    structured_opinion: dict | None = None


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def text_values(value, files):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from text_values(item, files)
    elif isinstance(value, dict):
        if value.get("type") in {"file", "input_file"}:
            file = value.get("file", value)
            yield files[file["file_id"]].decode("utf-8")
        else:
            for key in ("text", "content", "output", "arguments"):
                if key in value:
                    yield from text_values(value[key], files)


@contextmanager
def fixture_provider():
    fixture = Provider()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def json_response(self, body, status=200, headers=None):
            data = json_bytes(body)
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(data)

        def sse(self, events):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for event in events:
                data = event.encode("utf-8")
                for offset in range(0, len(data), 7):
                    self.wfile.write(data[offset:offset + 7])
                    self.wfile.flush()

        def dispatch(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            content_type = self.headers.get("Content-Type", "")
            fixture.requests.append({"method": self.command, "path": self.path, "body": raw,
                                     "content_type": content_type})
            if fixture.unavailable:
                self.json_response({"error": "synthetic outage"}, 503)
                return
            if fixture.redirect:
                self.json_response({"error": "synthetic redirect"}, 307, {"Location": fixture.redirect})
                return
            if self.path == "/v1/files" and self.command == "POST":
                upload = BytesParser(policy=policy.default).parsebytes(
                    b"Content-Type: " + content_type.encode() + b"\r\nMIME-Version: 1.0\r\n\r\n" + raw)
                file = next(part for part in upload.iter_parts() if part.get_filename())
                uploads = sum(call["method"] == "POST" and call["path"] == "/v1/files" for call in fixture.requests)
                identifier = f"file-provider-{uploads}"
                fixture.files[identifier] = file.get_payload(decode=True)
                self.json_response({"id": identifier, "object": "file", "purpose": "user_data",
                                    "filename": file.get_filename(), "bytes": len(fixture.files[identifier]),
                                    "created_at": 1700000000, "status": "processed"})
                return
            if self.path.startswith("/v1/files/") and self.command == "DELETE":
                identifier = self.path.removeprefix("/v1/files/")
                if fixture.files.pop(identifier, None) is None:
                    self.json_response({"error": {"code": "file_not_found"}}, 404)
                else:
                    self.json_response({"id": identifier, "object": "file", "deleted": True})
                return
            if self.path == "/v1/models" and self.command == "GET":
                self.json_response({"object": "list", "data": [
                    {"id": "kavach-echo", "object": "model", "created": 1700000000, "owned_by": "fixture"}
                ]})
                return
            payload = json.loads(raw) if raw else {}
            if self.path == "/v1/embeddings":
                items = payload["input"] if isinstance(payload["input"], list) else [payload["input"]]
                self.json_response({"object": "list", "model": payload["model"], "usage": {
                    "prompt_tokens": len(items), "total_tokens": len(items)},
                    "data": [{"object": "embedding", "index": i, "embedding": [0.125, -0.25, 0.5]}
                             for i, _ in enumerate(items)]})
                return
            if self.path == "/v1/decisions":
                probabilities = dict(zip("abc", fixture.probabilities, strict=True))
                self.json_response({"answers": {"disposition": {
                    "type": "choice", "choice": max(probabilities, key=probabilities.get),
                    "probabilities": probabilities}}})
                return
            if self.path == "/api/generate":
                opinion = fixture.structured_opinion or {"recommendation": "HOLD", "evidenceIds": ["E1"]}
                self.json_response({"response": json.dumps(opinion)})
                return
            if self.path == "/v1/chat/completions":
                source = payload["messages"][-1]
                text = fixture.forced_text if fixture.forced_text is not None else "\n".join(
                    text_values(source, fixture.files))
                base = {"id": "chatcmpl-fixture", "created": 1700000000, "model": payload["model"]}
                if payload.get("tools"):
                    arguments = json.dumps({"value": text}, ensure_ascii=False)
                    message = {"role": "assistant", "content": None, "tool_calls": [
                        {"id": f"call_fixture_{index}", "type": "function",
                         "function": {"name": tool["function"]["name"], "arguments": arguments}}
                        for index, tool in enumerate(payload["tools"])
                    ]}
                    reason = "tool_calls"
                else:
                    message = {"role": "assistant", "content": text}
                    reason = "stop"
                if not payload.get("stream"):
                    self.json_response({**base, "object": "chat.completion", "choices": [
                        {"index": 0, "message": message, "finish_reason": reason}]})
                else:
                    def chunk(delta, finish=None):
                        packet = {**base, "object": "chat.completion.chunk", "choices": [
                            {"index": 0, "delta": delta, "finish_reason": finish}]}
                        return f"data: {json.dumps(packet, ensure_ascii=False)}\n\n"

                    if reason == "tool_calls":
                        pieces = [chunk({"role": "assistant"})]
                        for index, tool in enumerate(message["tool_calls"]):
                            begin = {**tool, "index": index, "function": {**tool["function"], "arguments": ""}}
                            pieces.append(chunk({"tool_calls": [begin]}))
                            pieces.extend(chunk({"tool_calls": [
                                {"index": index, "function": {"arguments": arguments[i:i + 5]}}
                            ]}) for i in range(0, len(arguments), 5))
                    else:
                        pieces = [chunk({"role": "assistant"}), *(chunk({"content": text[i:i + 5]})
                                                                 for i in range(0, len(text), 5))]
                    self.sse([*pieces, chunk({}, reason), "data: [DONE]\n\n"])
                return
            if self.path == "/v1/responses":
                source = payload["input"]
                text = fixture.forced_text if fixture.forced_text is not None else "\n".join(
                    text_values(source, fixture.files))
                item = {"type": "message", "role": "assistant", "id": "msg_fixture", "status": "completed",
                        "content": [{"type": "output_text", "text": text, "annotations": []}]}
                if payload.get("tools"):
                    item = {"type": "function_call", "name": payload["tools"][0]["name"],
                            "id": "fc_fixture", "call_id": "call_fixture", "status": "completed",
                            "arguments": json.dumps({"value": text}, ensure_ascii=False)}
                response = {"id": "resp_fixture", "object": "response", "created_at": 1700000000,
                            "model": payload["model"], "status": "completed", "output": [item]}
                if not payload.get("stream"):
                    self.json_response(response)
                    return

                sequence = 0

                def event(name, **fields):
                    nonlocal sequence
                    packet = {"type": name, "sequence_number": sequence, **fields}
                    sequence += 1
                    return f"event: {name}\ndata: {json.dumps(packet, ensure_ascii=False)}\n\n"

                started = event("response.created", response={**response, "output": [], "status": "in_progress"})
                if item["type"] == "function_call":
                    arguments = item["arguments"]
                    fields = {"item_id": item["id"], "output_index": 0}
                    self.sse([
                        started,
                        event("response.output_item.added", output_index=0,
                              item={**item, "status": "in_progress", "arguments": ""}),
                        *(event("response.function_call_arguments.delta", delta=arguments[i:i + 5], **fields)
                          for i in range(0, len(arguments), 5)),
                        event("response.function_call_arguments.done", arguments=arguments, **fields),
                        event("response.output_item.done", output_index=0, item=item),
                        event("response.completed", response=response),
                    ])
                    return

                anchors = {"item_id": item["id"], "output_index": 0, "content_index": 0}
                part = item["content"][0]
                self.sse([
                    started,
                    event("response.output_item.added", output_index=0,
                          item={**item, "status": "in_progress", "content": []}),
                    event("response.content_part.added", part={**part, "text": ""}, **anchors),
                    *(event("response.output_text.delta", delta=text[i:i + 5], **anchors)
                      for i in range(0, len(text), 5)),
                    event("response.output_text.done", text=text, logprobs=[], **anchors),
                    event("response.content_part.done", part=part, **anchors),
                    event("response.output_item.done", output_index=0, item=item),
                    event("response.completed", response=response),
                ])
                return
            self.json_response({"error": "unknown fixture route"}, 404)

        do_GET = do_POST = do_DELETE = dispatch

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    fixture.url = f"http://127.0.0.1:{server.server_port}"
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        yield fixture
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
