"""Detached Ed25519 receipts for locally checked, masked assistant dispatches."""

import argparse
import base64
import hashlib
import hmac
import json
import re
import sys
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

_DOMAIN = b"kavach/assistant-disclosure-receipt/ed25519/v1"
_FIELDS = {"version", "scope_sha256", "route", "policy_digest", "destination", "request_sha256",
           "reply_sha256", "state"}
_HEX = re.compile(r"[0-9a-f]{64}\Z")
_MAX_BYTES = 2 * 1024 * 1024


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _digest(value):
    return hashlib.sha256(value).hexdigest()


def _reply_digest(value):
    """Hash the exact UTF-8 reply bytes selected and checked by the caller."""
    if type(value) is not bytes or len(value) > _MAX_BYTES:
        raise ValueError
    value.decode("utf-8")
    return _digest(value)


def _public_string(key):
    return base64.b64encode(key.public_bytes(serialization.Encoding.Raw,
                                             serialization.PublicFormat.Raw)).decode("ascii")


def _load_public(encoded):
    if not isinstance(encoded, str):
        raise ValueError
    try:
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) != 32:
            raise ValueError
        return Ed25519PublicKey.from_public_bytes(raw)
    except (ValueError, TypeError):
        raise ValueError from None


class ReceiptSigner:
    def __init__(self, key: bytes):
        if not isinstance(key, bytes) or len(key) < 32:
            raise ValueError("receipt key must contain at least 32 bytes")
        derived = hmac.digest(key, _DOMAIN, "sha256")
        self._private = Ed25519PrivateKey.from_private_bytes(derived)
        self._scope_key = hmac.digest(key, _DOMAIN + b"/scope", "sha256")

    @property
    def public_key(self) -> str:
        return _public_string(self._private.public_key())

    def issue(self, *, scope, route: str, policy_digest: str, destination: str,
              request_bytes: bytes, reply_bytes: bytes, state: str) -> dict:
        if (type(route) is not str or not route or len(route) > 256
                or type(destination) is not str or not destination or len(destination) > 512
                or type(policy_digest) is not str or not _HEX.fullmatch(policy_digest)
                or type(request_bytes) is not bytes or len(request_bytes) > _MAX_BYTES
                or type(reply_bytes) is not bytes or len(reply_bytes) > _MAX_BYTES
                or state != "masked"):
            raise ValueError("invalid receipt input")
        scope_digest = hmac.digest(self._scope_key, _canonical(scope), "sha256").hex()
        try:
            reply_digest = _reply_digest(reply_bytes)
        except (ValueError, UnicodeDecodeError):
            raise ValueError("invalid checked reply bytes") from None
        body = {"version": 1, "scope_sha256": scope_digest, "route": route,
                "policy_digest": policy_digest, "destination": destination,
                "request_sha256": _digest(request_bytes), "reply_sha256": reply_digest,
                "state": state}
        signature = self._private.sign(_canonical(body))
        return {**body, "signature": base64.b64encode(signature).decode("ascii")}


def verify(receipt: dict, public_key: str, *, request_bytes: bytes, reply_bytes: bytes) -> bool:
    """Verify signature and supplied wire bytes against the signed receipt."""
    if (type(receipt) is not dict or set(receipt) != _FIELDS | {"signature"}
            or receipt.get("version") != 1 or type(request_bytes) is not bytes or type(reply_bytes) is not bytes
            or len(request_bytes) > _MAX_BYTES or len(reply_bytes) > _MAX_BYTES):
        return False
    try:
        if any(type(receipt.get(field)) is not str for field in
               ("scope_sha256", "route", "policy_digest", "destination", "request_sha256", "reply_sha256", "state")):
            return False
        if any(not _HEX.fullmatch(receipt[field]) for field in ("scope_sha256", "policy_digest", "request_sha256", "reply_sha256")):
            return False
        if (receipt["request_sha256"] != _digest(request_bytes)
                or receipt["reply_sha256"] != _reply_digest(reply_bytes)):
            return False
        if receipt["state"] != "masked":
            return False
        signature = base64.b64decode(receipt["signature"], validate=True)
        body = {key: receipt[key] for key in _FIELDS}
        _load_public(public_key).verify(signature, _canonical(body))
        return True
    except (ValueError, TypeError, KeyError, UnicodeDecodeError, InvalidSignature):
        return False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    check = sub.add_parser("verify", help="verify a receipt and the supplied request/reply bytes")
    check.add_argument("--receipt", required=True, type=Path)
    check.add_argument("--public-key", required=True, help="pinned base64 Ed25519 public key")
    check.add_argument("--request", required=True, type=Path)
    check.add_argument("--reply", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        receipt = json.loads(_read_limited(args.receipt))
        request_bytes = _read_limited(args.request)
        reply_bytes = _read_limited(args.reply)
        if verify(receipt, args.public_key, request_bytes=request_bytes, reply_bytes=reply_bytes):
            print("Receipt verified.")
            return 0
    except (OSError, ValueError, UnicodeDecodeError):
        pass
    print("Receipt verification failed.", file=sys.stderr)
    return 1


def _read_limited(path):
    with path.open("rb") as stream:
        raw = stream.read(_MAX_BYTES + 1)
    if len(raw) > _MAX_BYTES:
        raise ValueError
    return raw


if __name__ == "__main__":
    sys.exit(main())
