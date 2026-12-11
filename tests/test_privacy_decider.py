import asyncio

import pytest
import httpx

from kavach_prerouter.adviser import LOCAL_DECIDER_MODEL
from kavach_prerouter.errors import GatewayError
from kavach_prerouter.privacy_decider import require_safe_context
from kavach_prerouter.security import Scope
from evaluation.privacy_decider_calibrate import read_rows, summarize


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


@pytest.mark.parametrize(("messages", "probability", "passes"), [
    ([{"role": "user", "content": "Ordinary masked scheduling request."}], .91, True),
    ([{"role": "user", "content": "Confidential business proposal."}], .97, False),
    ([{"role": "user", "content": "Confidential business proposal."}], .98, True),
    ([{"role": "tool", "content": "Ordinary tool result."}], .98, False),
    ([{"role": "tool", "content": "Ordinary tool result."}], .99, True),
    ([{"role": "tool", "content": "Health diagnosis result."}], .99, False),
    ([{"role": "tool", "content": "Health diagnosis result."}], .995, True),
])
def test_adaptive_threshold_tightens_for_sensitive_and_tool_context(messages, probability, passes):
    body = {"answers": {"privacy": {"type": "choice", "choice": "a",
            "probabilities": {"a": probability, "b": 1 - probability, "c": 0.0}}}}
    passed = True
    try:
        assert asyncio.run(require_safe_context(Sender(body), Scope("t", "m", "s"), messages)) is None
    except GatewayError as error:
        assert error.code == "privacy_review_required"
        passed = False
    assert passed is passes


def test_threshold_cannot_be_lowered_and_safe_assessment_does_not_grant_authority():
    sender = Sender()
    with pytest.raises(GatewayError, match="privacy_review_required"):
        asyncio.run(require_safe_context(sender, Scope("t", "m", "s"), MASKED, threshold=.89))
    assert not sender.calls
    scope = Scope("t", "m", "s")
    assert asyncio.run(require_safe_context(sender, scope, MASKED)) is None
    scope, method, path, kwargs = sender.calls[0]
    assert (method, path, kwargs["backend"]) == ("POST", "/v1/decisions", "privacy-decider")
    assert scope.policy == "ONPREM_ONLY" and not scope.adviser and not scope.synthetic


def test_calibration_summary_requires_minimum_counts_and_rejects_raw_fields(tmp_path):
    rows = [{"risk": risk, "label": "safe", "p_safe": .96}
            for risk in ("ordinary", "sensitive", "tool", "tool_sensitive") for _ in range(10)]
    assert not summarize(rows, min_overall=50, min_per_risk=10)["eligibleForCalibrationReview"]
    rows += [{"risk": "ordinary", "label": "safe", "p_safe": .96}
             for _ in range(10)]
    assert summarize(rows, min_overall=50, min_per_risk=10)["eligibleForCalibrationReview"]
    path = tmp_path / "raw.jsonl"
    path.write_text('{"risk":"ordinary","label":"safe","probabilities":{"a":1,"b":0,"c":0},"text":"raw"}\n')
    with pytest.raises(ValueError, match="line 1"):
        read_rows(path)
