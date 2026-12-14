"""Verify a signed OpenRouter exchange against a locally reconstructed public draft."""
import json
import os
import sys

from .client import _COMPLETIONS, RequestError, _read_limited
from .codex_privacy import PROMPT_INSTRUCTIONS
from .connected_provider import valid_route
from .receipts import _load_public, verify


def checker(public_key_file, instruction):
    """Build the expected bytes independently. No private record or provider key is needed."""
    key = _read_limited(public_key_file, 128).decode("ascii").strip()
    _load_public(key)
    provider = os.getenv("KAVACH_OPENROUTER_PROVIDER")
    model = os.getenv("KAVACH_OPENROUTER_MODEL")
    if not valid_route(provider, model):
        raise ValueError("Invalid route")
    destination = f"https://openrouter.ai/api/v1/chat/completions ({provider})"
    expected = {
        "model": model,
        "messages": [{"role": "system", "content": PROMPT_INSTRUCTIONS},
                     {"role": "user", "content": instruction}],
        "provider": {"only": [provider], "allow_fallbacks": False, "data_collection": "deny", "zdr": True},
        "store": False, "stream": False,
    }
    wire = json.dumps(expected, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    def check(receipt, answer):
        if (not verify(receipt, key, request_bytes=wire, reply_bytes=answer.encode("utf-8"))
                or receipt["destination"] != destination or receipt["route"] != _COMPLETIONS):
            raise RequestError("unverified_draft")
        # A separate stream keeps the receipt apart from the private output.
        print(json.dumps(receipt, sort_keys=True), file=sys.stderr, flush=True)

    return check
