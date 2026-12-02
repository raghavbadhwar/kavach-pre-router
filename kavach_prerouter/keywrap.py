"""Local key wrapping for the vault master key."""

import os
import re
import stat
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .errors import GatewayError


_MAGIC = b"KAVACH-STORAGE-KEY-V1\x00"
_CONTEXT = b"kavach/storage-key-envelope/v1"


def _private_bytes(path: Path, limit: int) -> bytes:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
            raise ValueError
        data = handle.read(limit + 1)
    if len(data) > limit:
        raise ValueError
    return data


def _key(path: Path) -> bytes:
    raw = _private_bytes(path, 66).strip()
    if re.fullmatch(rb"[a-fA-F0-9]{64}", raw) is None:
        raise ValueError
    return bytes.fromhex(raw.decode("ascii"))


def seal_storage_key(key_file: Path, wrapping_key_file: Path) -> bytes:
    try:
        key = _key(key_file)
        wrapper = _key(wrapping_key_file)
        if key == wrapper:
            raise ValueError
        nonce = os.urandom(12)
        return _MAGIC + nonce + AESGCM(wrapper).encrypt(nonce, key, _CONTEXT)
    except (OSError, ValueError):
        raise GatewayError(400, "invalid_storage_key_envelope") from None


def open_storage_key(key_file: Path, wrapping_key_file: Path) -> bytes:
    try:
        body = _private_bytes(key_file, len(_MAGIC) + 60)
        if not body.startswith(_MAGIC) or len(body) != len(_MAGIC) + 60:
            raise ValueError
        payload = body[len(_MAGIC):]
        return AESGCM(_key(wrapping_key_file)).decrypt(payload[:12], payload[12:], _CONTEXT)
    except (OSError, ValueError, InvalidTag):
        raise GatewayError(400, "invalid_storage_key_envelope") from None
