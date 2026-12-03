"""Inspect, edit and approve a local held request by version and exact SHA-256."""

import argparse
import base64
import binascii
import json
import os
import re
import sys
from pathlib import Path

import httpx

from .codex_summary import CODEX_SUMMARY, DOCUMENT_SUMMARY
from .errors import GatewayError
from .security import _loopback_origin


def local_client(gateway, token_file):
    origin = _loopback_origin(gateway)
    if origin is None or (os.name == "posix" and token_file.stat().st_mode & 0o077):
        raise ValueError
    token = token_file.read_text(encoding="ascii").strip()
    return httpx.Client(base_url=origin, trust_env=False, follow_redirects=False,
                        headers={"Authorization": "Bearer " + token}, timeout=45)


def submit_document(gateway, token_file, document, *, cloud):
    try:
        with local_client(gateway, token_file) as client, document.open("rb") as stream:
            reply = client.post(CODEX_SUMMARY if cloud else DOCUMENT_SUMMARY,
                                files={"file": ("document" + document.suffix, stream, "application/octet-stream")},
                                data={"purpose": "user_data"})
        result = reply.json()
        if not reply.is_success:
            print(f"Document summary returned HTTP {reply.status_code}.", file=sys.stderr)
            return 1
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    except (ValueError, OSError, httpx.HTTPError, GatewayError):
        print("Document submission requires a readable local file, private token file and loopback gateway.",
              file=sys.stderr)
        return 2


def main():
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
    prepare = actions.add_parser("prepare", help="stage the immutable Codex document projection")
    prepare.add_argument("--version", required=True, type=int)
    for name in ("approve", "dispatch", "codex-dispatch"):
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
            else:
                if not re.fullmatch(r"[0-9a-f]{64}", args.sha256):
                    parser.error("expected the SHA-256 digest from inspection")
                reply = client.post(path + "/" + args.action, json={"version": args.version, "sha256": args.sha256})
            if not reply.is_success:
                print(f"Review action returned HTTP {reply.status_code}.", file=sys.stderr)
                return 1
            data = reply.json()
            if args.action not in {"dispatch", "codex-dispatch"}:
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
