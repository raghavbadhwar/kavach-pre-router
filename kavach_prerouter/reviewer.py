"""Inspect, edit and approve a local held request by version and exact SHA-256."""

import argparse
import base64
import binascii
import json
import os
import re
import stat
import sys
from pathlib import Path

import httpx

from .codex_privacy import CODEX_PROMPTS, MAX_PROMPT_BYTES
from .codex_summary import CODEX_SUMMARY, DOCUMENT_SUMMARY
from .documents import MAX_SENSITIVE_VALUES_BYTES
from .document_worker import MAX_UPLOAD_BYTES
from .errors import GatewayError
from .json_input import strict_loads
from .security import _loopback_origin

def authorization(token_file):
    fd = os.open(token_file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
            raise ValueError
        token = stream.read(16385).strip()
    if not re.fullmatch(rb"[!-~]{1,16384}", token):
        raise ValueError
    return "Bearer " + token.decode("ascii")


def local_client(gateway, token_file):
    origin = _loopback_origin(gateway)
    if origin is None:
        raise ValueError
    return httpx.Client(base_url=origin, trust_env=False, follow_redirects=False,
                        headers={"Authorization": authorization(token_file)}, timeout=45)


def submit_file(gateway, token_file, source, route, *, upload, sensitive_file=None):
    try:
        sensitive_values = []
        if sensitive_file is not None:
            with sensitive_file.open("rb") as stream:
                raw = stream.read(MAX_SENSITIVE_VALUES_BYTES + 1)
            if len(raw) > MAX_SENSITIVE_VALUES_BYTES:
                raise ValueError
            sensitive_values = strict_loads(raw.decode("utf-8"))
            if type(sensitive_values) is not list:
                raise ValueError
        with local_client(gateway, token_file) as client, source.open("rb") as stream:
            if upload:
                data = {"purpose": "user_data"}
                if sensitive_values:
                    data["sensitive_values"] = json.dumps(sensitive_values, ensure_ascii=False)
                reply = client.post(route, data=data,
                                    files={"file": ("document" + source.suffix, stream, "application/octet-stream")})
            else:
                raw = stream.read(MAX_PROMPT_BYTES + 1)
                if len(raw) > MAX_PROMPT_BYTES:
                    raise ValueError
                reply = client.post(route, json={"text": raw.decode("utf-8"), "sensitive_values": sensitive_values})
        if not reply.is_success:
            code = reply.json().get("error", {}).get("code", "")
            if not isinstance(code, str) or not re.fullmatch(r"[a-z_]{1,64}", code):
                code = "gateway_error"
            print(f"Submission returned HTTP {reply.status_code} ({code}).", file=sys.stderr)
            return 1
        print(json.dumps(reply.json(), indent=2, ensure_ascii=False))
        return 0
    except (ValueError, OSError, httpx.HTTPError, GatewayError, RecursionError):
        print("Submission requires a readable local file, valid declarations, a private token file and a loopback gateway.",
              file=sys.stderr)
        return 2


def submit_document(gateway, token_file, document, *, cloud):
    return submit_file(gateway, token_file, document, CODEX_SUMMARY if cloud else DOCUMENT_SUMMARY, upload=True)


def submit_assist(gateway, token_file, prompt, source=None):
    """Place a bounded assistant request in the local manual review queue."""
    from .assist import MODEL, REVIEWS

    try:
        prompt = prompt or ""
        if len(prompt.encode("utf-8")) > MAX_PROMPT_BYTES:
            raise ValueError
        with local_client(gateway, token_file) as client:
            if source is None:
                reply = client.post(REVIEWS, json={"model": MODEL, "prompt": prompt})
            else:
                with source.open("rb") as stream:
                    content = stream.read(MAX_UPLOAD_BYTES + 1)
                if len(content) > MAX_UPLOAD_BYTES:
                    raise ValueError
                fields = {"model": MODEL, "purpose": "assistants", "prompt": prompt}
                reply = client.post(
                    REVIEWS, data=fields,
                    files={"file": ("document" + source.suffix, content, "application/octet-stream")},
                )
        if reply.status_code != 202:
            print(f"Review submission returned HTTP {reply.status_code}.", file=sys.stderr)
            return 1
        data = reply.json()
        if not isinstance(data, dict):
            raise ValueError
        identifier, version, state = data.get("review_id"), data.get("version"), data.get("state")
        if (not isinstance(identifier, str) or not re.fullmatch(r"review_[0-9a-f]{32}", identifier)
                or type(version) is not int or version < 1 or state != "held"):
            raise ValueError
        print(json.dumps({"review_id": identifier, "version": version, "state": state}))
        return 0
    except (ValueError, OSError, httpx.HTTPError, GatewayError, RecursionError):
        print("Review submission failed local validation or could not reach the local gateway.", file=sys.stderr)
        return 2


def submit_main(argv):
    parser = argparse.ArgumentParser(description="Submit an assistant request to local manual review.")
    parser.add_argument("--gateway", default="http://127.0.0.1:3916")
    parser.add_argument("--token-file", required=True, type=Path)
    parser.add_argument("--file", type=Path)
    parser.add_argument("prompt", nargs="?")
    args = parser.parse_args(argv)
    prompt = args.prompt if args.prompt is not None else sys.stdin.read(MAX_PROMPT_BYTES + 1)
    return submit_assist(args.gateway, args.token_file, prompt, args.file)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "submit":
        return submit_main(argv[1:])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gateway", default="http://127.0.0.1:3916")
    parser.add_argument("--token-file", required=True, type=Path)
    parser.add_argument("review_id")
    actions = parser.add_subparsers(dest="action", required=True)
    inspect = actions.add_parser("inspect")
    inspect.add_argument("--show-source", action="store_true", help="show source returned to a reveal-authorized reviewer")
    edit = actions.add_parser("edit")
    edit.add_argument("--version", required=True, type=int)
    edit.add_argument("--text-file", required=True, type=Path)
    prepare = actions.add_parser("prepare", help="stage the immutable provider request")
    prepare.add_argument("--version", required=True, type=int)
    correct = actions.add_parser("correct", help="retire a proposal and protect additional source terms locally")
    correct.add_argument("--version", required=True, type=int)
    correct.add_argument("--terms-file", required=True, type=Path, help="private JSON array of source literals")
    for name in ("approve", "dispatch", "codex-dispatch", "assist-dispatch"):
        sub = actions.add_parser(name)
        sub.add_argument("--version", required=True, type=int)
        sub.add_argument("--sha256", required=True, help="digest of the inspected release bytes")
    args = parser.parse_args()
    try:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", args.review_id):
            parser.error("use the opaque review identifier")
        if args.action != "inspect" and args.version < 1:
            parser.error("version must be positive")
        path = f"/internal/v1/reviews/{args.review_id}"
        with local_client(args.gateway, args.token_file) as client:
            if args.action == "inspect":
                reply = client.get(path)
            elif args.action == "edit":
                reply = client.put(path, json={"version": args.version, "text": args.text_file.read_text()})
            elif args.action == "prepare":
                reply = client.post(path + "/prepare", json={"version": args.version})
            elif args.action == "correct":
                if args.terms_file.stat().st_mode & 0o077:
                    raise ValueError
                with args.terms_file.open("rb") as stream:
                    terms = stream.read(MAX_SENSITIVE_VALUES_BYTES + 1)
                if len(terms) > MAX_SENSITIVE_VALUES_BYTES:
                    raise ValueError
                reply = client.post(path + "/correct", json={"version": args.version, "terms": strict_loads(terms)})
            else:
                if not re.fullmatch(r"[0-9a-f]{64}", args.sha256):
                    parser.error("expected the SHA-256 digest from inspection")
                reply = client.post(path + "/" + args.action, json={"version": args.version, "sha256": args.sha256})
            if not reply.is_success:
                print(f"Review action returned HTTP {reply.status_code}.", file=sys.stderr)
                return 1
            data = reply.json()
            if args.action not in {"dispatch", "codex-dispatch", "assist-dispatch"}:
                if not getattr(args, "show_source", False):
                    data.pop("source", None)
                encoded = data.get("bytes_b64")
                if encoded:
                    data["provider_bytes_utf8"] = base64.b64decode(encoded, validate=True).decode("utf-8", "backslashreplace")
            print(json.dumps(data, indent=2, ensure_ascii=False))
            return 0
    except (ValueError, OSError, httpx.HTTPError, RuntimeError, GatewayError, binascii.Error):
        parser.exit(2, "Review command failed to validate its local inputs or gateway response.\n")


if __name__ == "__main__":
    sys.exit(main())
