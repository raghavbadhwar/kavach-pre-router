"""Local chat-completions client and MCP stdio bridge for Kavach."""

import argparse
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

from .document_worker import MAX_PROMPT_BYTES, MAX_UPLOAD_BYTES
from .errors import GatewayError
from .local_transport import _loopback_origin, authorization, local_client

_RESPONSE_LIMIT = 2 * 1024 * 1024
_MCP_LINE_LIMIT = 128 * 1024
_COMPLETIONS = "/v1/chat/completions"
_DOCUMENT = "/internal/v1/assist/document"
_TOOL = {
    "name": "kavach_ask",
    "description": "Ask the local Kavach assistant.",
    "inputSchema": {"type": "object", "properties": {"prompt": {"type": "string"}},
                     "required": ["prompt"], "additionalProperties": False},
}


class RequestError(Exception):
    def __init__(self, code):
        self.code = code


def _chat_text(data, require_masked):
    if type(data) is not dict:
        raise ValueError
    if require_masked:
        verification = data.get("kavach_verification")
        if type(verification) is not dict or verification.get("state") != "masked":
            raise ValueError
    choices = data.get("choices")
    if type(choices) is not list or not choices or type(choices[0]) is not dict:
        raise ValueError
    message = choices[0].get("message")
    if type(message) is not dict or type(message.get("content")) is not str:
        raise ValueError
    return message["content"]


def _read_limited(path, limit):
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError
    return data


def _validate(prompt):
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt.encode("utf-8")) > MAX_PROMPT_BYTES:
        raise ValueError


def _payload(prompt, model):
    return {"model": model, "messages": [{"role": "user", "content": prompt}]}


def _answer(body, success, require_masked, check_receipt=None):
    if not success:
        try:
            error = json.loads(body).get("error", {}).get("code", "")
        except (ValueError, AttributeError, TypeError):
            error = ""
        code = error if isinstance(error, str) and re.fullmatch(r"[a-z_]{1,64}", error) else "gateway_error"
        raise RequestError(code)
    from .json_input import strict_loads
    data = strict_loads(body)
    answer = _chat_text(data, require_masked)
    if check_receipt:
        proof = data.get("kavach_verification")
        check_receipt(proof.get("receipt") if type(proof) is dict else None, answer)
    return answer


def _ask_local(gateway, token_file, prompt, model, *, require_masked=False, check_receipt=None):
    """One plain HTTP request to a validated loopback address.

    HTTPConnection has no environment proxies, redirect or cookie handling.
    Use the full transport for HTTPS or multipart uploads.
    """
    _validate(prompt)
    origin = _loopback_origin(gateway)
    if origin is None or not origin.startswith("http://"):
        raise ValueError
    headers = {"Authorization": authorization(token_file), "Content-Type": "application/json"}
    if require_masked:
        headers["X-Kavach-Agent"] = "1"
    target = urlsplit(origin)
    connection = HTTPConnection(target.hostname, target.port, timeout=5)
    try:
        connection.connect()
        connection.sock.settimeout(100)
        data = json.dumps(_payload(prompt, model), ensure_ascii=False, separators=(",", ":")).encode()
        connection.request("POST", _COMPLETIONS, data, headers)
        with connection.getresponse() as response:
            body = response.read(_RESPONSE_LIMIT + 1)
            if len(body) > _RESPONSE_LIMIT or response.length:
                raise ValueError
            return _answer(body, 200 <= response.status < 300, require_masked, check_receipt)
    finally:
        connection.close()


def _response_bytes(reply, limit):
    body = bytearray()
    for block in reply.iter_bytes():
        body.extend(block)
        if len(body) > limit:
            raise ValueError
    return body


def _request(client, prompt, model, document=None, *, require_masked=False, check_receipt=None):
    _validate(prompt)
    if document is None:
        req = client.build_request("POST", _COMPLETIONS,
                                  json=_payload(prompt, model))
    else:
        req = client.build_request("POST", _DOCUMENT,
                                  data={"purpose": "assistants", "prompt": prompt, "model": model},
                                  files={"file": ("document" + document.suffix, _read_limited(document, MAX_UPLOAD_BYTES),
                                                  "application/octet-stream")})
    reply = client.send(req, stream=True)
    try:
        return _answer(_response_bytes(reply, _RESPONSE_LIMIT), reply.is_success, require_masked, check_receipt)
    finally:
        reply.close()


def _client(gateway, token_file, mcp=False):
    import httpx

    client = local_client(gateway, token_file)
    client.timeout = httpx.Timeout(100, connect=5)
    if mcp:
        client.headers["X-Kavach-Agent"] = "1"
    return client


@contextmanager
def text_requests(gateway, token_file, model, *, agent=False, check_receipt=None):
    """Reuse the process. Read the current credential for each independent prompt."""
    if gateway.startswith("http://"):
        _loopback_origin(gateway)
        authorization(token_file)
        yield lambda prompt: _ask_local(gateway, token_file, prompt, model, require_masked=agent,
                                       check_receipt=check_receipt)
        return
    import httpx
    try:
        with _client(gateway, token_file, mcp=agent) as client:
            def request(prompt):
                client.headers["Authorization"] = authorization(token_file)
                return _request(client, prompt, model, require_masked=agent, check_receipt=check_receipt)

            yield request
    except httpx.HTTPError:
        raise ValueError from None


def _receipt_key(args):
    import httpx
    from .receipts import _load_public
    try:
        with _client(args.gateway, args.token_file, mcp=True) as client:
            with client.stream("GET", "/internal/v1/assist/receipt-key") as reply:
                reply.raise_for_status()
                data = json.loads(_response_bytes(reply, 1024))
        if not isinstance(data, dict) or data.keys() != {"public_key"}:
            raise ValueError
        _load_public(data["public_key"])
        return data["public_key"]
    except httpx.HTTPError:
        raise ValueError from None


def _jsonl(args):
    """Submit one independent prompt per line. Stop on the first error without retrying."""
    from .json_input import strict_loads

    agent = args.action == "pipe"
    with text_requests(args.gateway, args.token_file, args.model, agent=agent) as request:
        while line := sys.stdin.buffer.readline(_MCP_LINE_LIMIT + 1):
            if len(line) > _MCP_LINE_LIMIT:
                raise ValueError
            item = strict_loads(line.decode("utf-8"))
            if type(item) is not dict or item.keys() != {"prompt"}:
                raise ValueError
            answer = request(item["prompt"])
            print(json.dumps({"answer": answer}), flush=True)


def _mcp(gateway, token_file, model):
    with text_requests(gateway, token_file, model, agent=True) as request:
        while True:
            ident = None
            line = sys.stdin.readline(_MCP_LINE_LIMIT + 1)
            if not line:
                break
            try:
                if len(line.encode("utf-8")) > _MCP_LINE_LIMIT:
                    if not line.endswith("\n"):
                        while True:
                            tail = sys.stdin.readline(_MCP_LINE_LIMIT + 1)
                            if not tail or tail.endswith("\n"):
                                break
                    raise ValueError
                message = json.loads(line)
                if type(message) is not dict or message.get("jsonrpc") != "2.0":
                    raise ValueError
                method = message.get("method")
                ident = message.get("id")
                if method == "notifications/initialized":
                    continue
                if method == "initialize":
                    result = {"protocolVersion": message.get("params", {}).get("protocolVersion", "2024-11-05"),
                              "capabilities": {"tools": {}}, "serverInfo": {"name": "kavach", "version": "1.0"}}
                elif method == "ping":
                    result = {}
                elif method == "tools/list":
                    result = {"tools": [_TOOL]}
                elif method == "tools/call":
                    params = message.get("params", {})
                    args = params.get("arguments", {}) if type(params) is dict else {}
                    if (type(params) is not dict or params.get("name") != "kavach_ask" or type(args) is not dict
                            or set(args) != {"prompt"} or type(args["prompt"]) is not str):
                        raise ValueError
                    answer = request(args["prompt"])
                    result = {"content": [{"type": "text", "text": answer}], "isError": False}
                else:
                    raise LookupError
                if ident is not None:
                    print(json.dumps({"jsonrpc": "2.0", "id": ident, "result": result}, ensure_ascii=False), flush=True)
            except LookupError:
                if ident is not None:
                    print(json.dumps({"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": "Method not found"}}), flush=True)
            except Exception:
                if ident is not None:
                    print(json.dumps({"jsonrpc": "2.0", "id": ident, "error": {"code": -32603, "message": "Kavach request failed"}}), flush=True)
                ident = None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for name in ("ask", "mcp", "pipe", "receipt-key"):
        sub = actions.add_parser(name)
        sub.add_argument("--token-file", required=True, type=Path)
        sub.add_argument("--gateway", default="http://127.0.0.1:3916")
        if name != "receipt-key":
            sub.add_argument("--model", default="kavach-private")
        if name == "ask":
            sub.add_argument("--jsonl", action="store_true", help="Read one JSON prompt per line from stdin")
            sub.add_argument("--file", type=Path)
            sub.add_argument("prompt", nargs="?")
    args = parser.parse_args(argv)
    lines = args.action == "pipe" or (args.action == "ask" and args.jsonl)
    if args.action == "ask" and lines and (args.file or args.prompt is not None):
        parser.error("--jsonl reads stdin and cannot be combined with a file or prompt")
    try:
        if args.action == "receipt-key":
            print(_receipt_key(args))
            return 0
        if lines:
            _jsonl(args)
            return 0
        if args.action == "mcp":
            _mcp(args.gateway, args.token_file, args.model)
            return 0
        prompt = args.prompt if args.prompt is not None else sys.stdin.read(MAX_PROMPT_BYTES + 1)
        if args.file:
            import httpx
            try:
                with _client(args.gateway, args.token_file) as client:
                    answer = _request(client, prompt, args.model, args.file)
            except httpx.HTTPError:
                raise ValueError from None
        else:
            with text_requests(args.gateway, args.token_file, args.model) as request:
                answer = request(prompt)
        print(answer)
        return 0
    except RequestError as exc:
        if exc.code == "privacy_review_required":
            print("Kavach requires local privacy review before sending this request.", file=sys.stderr)
        else:
            print(f"Kavach request failed ({exc.code}).", file=sys.stderr)
        return 1
    except (ValueError, OSError, HTTPException, GatewayError, RecursionError):
        print("Kavach request failed validation or could not reach the local gateway.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
