"""Local chat-completions client and MCP stdio bridge for Kavach."""

import argparse
import json
import re
import sys
from pathlib import Path

import httpx

from .codex_privacy import MAX_PROMPT_BYTES
from .document_worker import MAX_UPLOAD_BYTES
from .errors import GatewayError
from .reviewer import authorization, local_client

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


def _request(client, prompt, model, document=None, *, require_masked=False):
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt.encode("utf-8")) > MAX_PROMPT_BYTES:
        raise ValueError
    if document is None:
        req = client.build_request("POST", _COMPLETIONS,
                                  json={"model": model, "messages": [{"role": "user", "content": prompt}]})
    else:
        req = client.build_request("POST", _DOCUMENT,
                                  data={"purpose": "assistants", "prompt": prompt, "model": model},
                                  files={"file": ("document" + document.suffix, _read_limited(document, MAX_UPLOAD_BYTES),
                                                  "application/octet-stream")})
    reply = client.send(req, stream=True)
    try:
        body = bytearray()
        for chunk in reply.iter_bytes():
            body.extend(chunk)
            if len(body) > _RESPONSE_LIMIT:
                raise ValueError
        if not reply.is_success:
            try:
                error = json.loads(body).get("error", {}).get("code", "")
            except (ValueError, AttributeError, TypeError):
                error = ""
            code = error if isinstance(error, str) and re.fullmatch(r"[a-z_]{1,64}", error) else "gateway_error"
            raise RequestError(code)
        try:
            data = json.loads(body)
        except (ValueError, UnicodeDecodeError):
            raise ValueError from None
        return _chat_text(data, require_masked)
    finally:
        reply.close()


def _client(gateway, token_file, mcp=False):
    client = local_client(gateway, token_file)
    client.timeout = httpx.Timeout(100, connect=5)
    if mcp:
        client.headers["X-Kavach-Agent"] = "1"
    return client


def _mcp(gateway, token_file, model):
    with _client(gateway, token_file, True) as client:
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
                    client.headers["Authorization"] = authorization(token_file)
                    answer = _request(client, args["prompt"], model, require_masked=True)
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
    for name in ("ask", "mcp"):
        sub = actions.add_parser(name)
        sub.add_argument("--token-file", required=True, type=Path)
        sub.add_argument("--gateway", default="http://127.0.0.1:3916")
        sub.add_argument("--model", default="kavach-private")
        if name == "ask":
            sub.add_argument("--file", type=Path)
            sub.add_argument("prompt", nargs="?")
    args = parser.parse_args(argv)
    try:
        if args.action == "mcp":
            _mcp(args.gateway, args.token_file, args.model)
            return 0
        prompt = args.prompt if args.prompt is not None else sys.stdin.read(MAX_PROMPT_BYTES + 1)
        if len(prompt.encode("utf-8")) > MAX_PROMPT_BYTES:
            raise ValueError
        with _client(args.gateway, args.token_file) as client:
            answer = _request(client, prompt, args.model, args.file)
        print(answer)
        return 0
    except RequestError as exc:
        if exc.code == "privacy_review_required":
            print("Kavach requires local privacy review before sending this request.", file=sys.stderr)
        else:
            print(f"Kavach request failed ({exc.code}).", file=sys.stderr)
        return 1
    except (ValueError, OSError, httpx.HTTPError, GatewayError):
        print("Kavach request failed validation or could not reach the local gateway.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
