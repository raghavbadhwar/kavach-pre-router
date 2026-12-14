"""Pinned, policy-gated OpenRouter transport."""

import json
import math
import os
import re
import stat

import httpx

from .egress_guard import check_egress
from .errors import GatewayError
from .json_input import strict_loads
from .security import _RejectProviderCookies, assert_active

_URL = "https://openrouter.ai/api/v1/chat/completions"
_MAX_RESPONSE = 2 * 1024 * 1024
_SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}(?:/[A-Za-z0-9][A-Za-z0-9._-]{0,127})?\Z")
_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9][A-Za-z0-9._:-]*)+\Z")


def valid_route(provider, model):
    return bool(provider and _SLUG.fullmatch(provider) and model and _MODEL.fullmatch(model))


def _private_key(path):
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.geteuid():
            raise ValueError
        key = handle.read(4097).strip()
    if not key or len(key) > 4096 or not re.fullmatch(rb"[!-~]+", key):
        raise ValueError
    return key.decode("ascii")


def _finite_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError
    return number


class ConnectedProvider:
    @classmethod
    def from_env(cls):
        key_file = os.getenv("KAVACH_OPENROUTER_KEY_FILE")
        provider = os.getenv("KAVACH_OPENROUTER_PROVIDER")
        model = os.getenv("KAVACH_OPENROUTER_MODEL")
        if key_file is None and provider is None and model is None:
            return None
        try:
            if not key_file or not valid_route(provider, model):
                raise ValueError
            return cls(_private_key(key_file), provider, model)
        except (OSError, ValueError):
            raise GatewayError(500, "invalid_connected_provider_configuration") from None

    def __init__(self, key, provider, model):
        self.model = model
        self.provider = provider
        self._key = key
        self._client = httpx.AsyncClient(trust_env=False, follow_redirects=False,
                                         timeout=httpx.Timeout(30, connect=5))
        self._client.cookies.jar.set_policy(_RejectProviderCookies())

    @property
    def destination(self):
        return f"{_URL} ({self.provider})"

    def serialize(self, payload):
        if (not isinstance(payload, dict) or set(payload) - {"model", "messages", "tools"}
                or payload.get("model") != self.model or "messages" not in payload):
            raise GatewayError(400, "invalid_connected_provider_request")
        body = dict(payload)
        body.update(provider={"only": [self.provider], "allow_fallbacks": False,
                              "data_collection": "deny", "zdr": True},
                    store=False, stream=False)
        try:
            return json.dumps(body, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        except (TypeError, ValueError, UnicodeError, RecursionError):
            raise GatewayError(400, "invalid_connected_provider_request") from None

    async def chat(self, scope, payload, check_policy, *, approved=None, private_terms=()):
        content = self.serialize(payload)
        if approved is not None and approved != content:
            raise GatewayError(409, "review_digest_mismatch")
        check_egress(content, private_terms)
        if not scope.qualified or "submit" not in scope.capabilities:
            raise GatewayError(403, "capability_denied")
        if scope.policy != "CLOUD_ALLOWED":
            raise GatewayError(403, "external_forbidden")
        assert_active(scope)
        if check_policy() is False:
            raise GatewayError(403, "external_forbidden")
        try:
            async with self._client.stream("POST", _URL, content=content,
                                           headers={"Authorization": f"Bearer {self._key}",
                                                    "Content-Type": "application/json",
                                                    "Accept-Encoding": "identity"}) as response:
                if response.status_code != 200 or response.headers.get("content-encoding", "identity").lower() != "identity":
                    raise GatewayError(502, "connected_provider_failed")
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(data) + len(chunk) > _MAX_RESPONSE:
                        raise GatewayError(502, "invalid_connected_provider_response")
                    data.extend(chunk)
            result = strict_loads(data.decode("utf-8"), parse_float=_finite_float)
            if not isinstance(result, dict):
                raise ValueError
            return result
        except GatewayError:
            raise
        except (httpx.HTTPError, ValueError, UnicodeError, RecursionError):
            raise GatewayError(502, "connected_provider_failed") from None

    async def aclose(self):
        await self._client.aclose()
