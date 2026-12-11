import asyncio

import pytest
import httpx

from kavach_prerouter.adviser import LOCAL_DECIDER_MODEL
from kavach_prerouter.errors import GatewayError
from kavach_prerouter.privacy_decider import require_safe_context
from kavach_prerouter.security import Scope


MASKED = [{"role": "user", "content": "Review protected item <KAVACH_0123456789abcdef0123456789abcdef>."}]
SAFE = {"answers": {"privacy": {"type": "choice", "choice": "a",
        "probabilities": {"a": 0.96, "b": 0.03, "c": 0.01}}}}


class Response:
    def __init__(self, body):
        self.body = body

    def json(self):
        return self.body


class Sender:
    def __init__(self, body=SAFE, error=None):
        self.body, self.error, self.calls = body, error, []

    async def request(self, scope, method, path, **kwargs):
        self.calls.append((scope, method, path, kwargs))
        if self.error:
            raise self.error
        return Response(self.body)


def test_safe_context_uses_pinned_local_decider_and_minimal_masked_projection():
    scope = Scope("tenant-a", "matter-a", "session-a")
    sender = Sender()
    assert asyncio.run(require_safe_context(sender, scope, MASKED)) is None
    sent_scope, method, path, kwargs = sender.calls[0]
    assert (sent_scope, method, path, kwargs["backend"]) == (scope, "POST", "/v1/decisions", "privacy-decider")
    body = kwargs["json"]
    assert body["model"] == LOCAL_DECIDER_MODEL
    assert body["state"] == {"messages": MASKED}
    assert "authorization" not in str(body).lower()
    assert "questions" in body and "protected" in body["questions"]["privacy"]["criteria"]["b"].lower()


@pytest.mark.parametrize("body", [
    {"answers": {"privacy": {"type": "choice", "choice": "b", "probabilities": {"a": .01, "b": .98, "c": .01}}}},
    {"answers": {"privacy": {"type": "choice", "choice": "c", "probabilities": {"a": .01, "b": .01, "c": .98}}}},
    {"answers": {"privacy": {"type": "choice", "choice": "a", "probabilities": {"a": .89, "b": .10, "c": .01}}}},
    {"answers": {"privacy": {"type": "choice", "choice": "a", "probabilities": {"a": .96, "b": .30, "c": .01}}}},
    {"answers": {"privacy": {"type": "choice", "choice": "a", "probabilities": {"a": float("nan"), "b": .03, "c": .01}}}},
    {"answers": {"privacy": {"type": "choice", "choice": "a", "probabilities": {"a": .96, "b": .03, "c": .01}}, "extra": {}}},
])
def test_concern_or_invalid_decision_fails_closed(body):
    with pytest.raises(GatewayError) as raised:
        asyncio.run(require_safe_context(Sender(body), Scope("t", "m", "s"), MASKED))
    assert (raised.value.status, raised.value.code) == (422, "privacy_review_required")


def test_errors_and_unbounded_or_unprojectable_input_fail_closed():
    for sender, messages in [
        (Sender(error=httpx.ConnectError("unavailable")), MASKED),
        (Sender(), [{"role": "user", "content": "x", "credential": "secret"}]),
        (Sender(), [{"role": "user", "content": "x" * 4001}]),
        (Sender(), []),
    ]:
        with pytest.raises(GatewayError, match="privacy_review_required"):
            asyncio.run(require_safe_context(sender, Scope("t", "m", "s"), messages))
