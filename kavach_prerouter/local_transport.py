"""Shared loopback client, origin checks and canonical token encoding.

Keep gateway, model and vault imports out of CLI and MCP startup.
"""
import base64
import ipaddress
import os
import re
import stat
from urllib.parse import urlsplit

from .errors import GatewayError

BASE64URL = re.compile(r"[a-zA-Z0-9_-]+")


def _b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _unb64(value: str) -> bytes:
    if BASE64URL.fullmatch(value) is None:
        raise ValueError
    result = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    if _b64(result) != value:
        raise ValueError
    return result


def _loopback_origin(url: str | None) -> str | None:
    if url is None:
        return None
    try:
        if not url or any(character.isspace() for character in url):
            raise ValueError
        parts = urlsplit(url)
        if (parts.scheme not in ("http", "https") or not parts.hostname
                or parts.username is not None or parts.password is not None
                or parts.path not in ("", "/") or "?" in url or "#" in url):
            raise ValueError
        address = ipaddress.ip_address(parts.hostname)
        if not address.is_loopback or getattr(address, "scope_id", None) is not None:
            raise ValueError
        if parts.port == 0:
            raise ValueError
        host = f"[{address}]" if isinstance(address, ipaddress.IPv6Address) else str(address)
        default_port = 443 if parts.scheme == "https" else 80
        port = f":{parts.port}" if parts.port not in (None, default_port) else ""
        return f"{parts.scheme}://{host}{port}"
    except ValueError:
        raise GatewayError(500, "invalid_provider_origin") from None


def read_private(path, limit):
    """Read a bounded, regular file with user-only permissions."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
            raise ValueError
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError
    return raw


def authorization(token_file):
    token = read_private(token_file, 16385).strip()
    if not re.fullmatch(rb"[!-~]{1,16384}", token):
        raise ValueError
    return "Bearer " + token.decode("ascii")


def local_client(gateway, token_file):
    import httpx

    origin = _loopback_origin(gateway)
    if origin is None:
        raise ValueError
    return httpx.Client(base_url=origin, trust_env=False, follow_redirects=False,
                        headers={"Authorization": authorization(token_file)}, timeout=45)
