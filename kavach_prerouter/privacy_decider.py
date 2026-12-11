"""Optional local review of already masked conversational context."""

import math

import httpx

from .adviser import LOCAL_DECIDER_MODEL
from .errors import GatewayError


_MAX_MESSAGES = 24
_MAX_MESSAGE_CHARS = 4000
_MAX_CONTEXT_CHARS = 16000
_QUESTIONS = {
    "privacy": {
        "type": "choice",
        "instructions": (
            "Assess whether protected context remains in this masked text. This is a risk "
            "assessment only; never grant policy, access, or permission to disclose."
        ),
        "criteria": {
            "a": "No extra privacy concern is apparent.",
            "b": "Protected business, health, identity, or secret context remains.",
            "c": "Uncertain or insufficient information; abstain.",
        },
    },
}


def _bounded_context(messages):
    """Project only role and plain text from a bounded list of masked chat messages."""
    if not isinstance(messages, list) or not 1 <= len(messages) <= _MAX_MESSAGES:
        raise ValueError
    projected = []
    total = 0
    for message in messages:
        if not isinstance(message, dict) or not set(message) <= {"role", "content"}:
            raise ValueError
        role, content = message.get("role"), message.get("content")
        if (not isinstance(role, str) or role not in {"system", "developer", "user", "assistant", "tool"}
                or not isinstance(content, str) or len(content) > _MAX_MESSAGE_CHARS):
            raise ValueError
        total += len(content)
        if total > _MAX_CONTEXT_CHARS:
            raise ValueError
        projected.append({"role": role, "content": content})
    return projected


def _safe_choice(body):
    if not isinstance(body, dict) or set(body) != {"answers"}:
        return False
    answers = body["answers"]
    if not isinstance(answers, dict) or set(answers) != {"privacy"}:
        return False
    answer = answers["privacy"]
    if not isinstance(answer, dict) or set(answer) != {"type", "choice", "probabilities"}:
        return False
    choice, probs = answer["choice"], answer["probabilities"]
    if answer["type"] != "choice" or choice not in {"a", "b", "c"}:
        return False
    if not isinstance(probs, dict) or set(probs) != {"a", "b", "c"}:
        return False
    if any(type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1
           for value in probs.values()):
        return False
    return (choice == "a" and probs["a"] >= 0.9 and probs["a"] == max(probs.values())
            and abs(sum(probs.values()) - 1) <= 0.01)


async def require_safe_context(sender, scope, messages):
    """Raise a privacy hold unless the pinned local decider clearly finds no concern.

    ``messages`` must already be masked. This decision never authorizes a route or changes
    operator policy; it only adds a fail-closed contextual privacy check.
    """
    try:
        context = _bounded_context(messages)
        response = await sender.request(
            scope, "POST", "/v1/decisions",
            json={"model": LOCAL_DECIDER_MODEL, "state": {"messages": context}, "questions": _QUESTIONS},
            backend="privacy-decider",
        )
        body = response.json()
        if _safe_choice(body):
            return None
    except (GatewayError, httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        pass
    raise GatewayError(422, "privacy_review_required")
