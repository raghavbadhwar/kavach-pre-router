"""Context-sensitive reply checks must preserve authorization and reply masking."""
import json
from types import SimpleNamespace

import pytest

from kavach_prerouter.codex_privacy import check_reply, mask_prompt
from kavach_prerouter.errors import GatewayError
from tests.test_context_privacy import FakeVault

HUMAN = SimpleNamespace(capabilities={"reveal"})
SECRET = "case@fixture.invalid"


def _local(fn):
    fn.source_context = True
    return fn


@pytest.mark.parametrize("wrapped", [False, True])
def test_contextual_copy_still_checks_generated_spans_and_private_terms(wrapped):
    vault = FakeVault()
    token = mask_prompt(HUMAN, "r1", SECRET, [], vault)
    text = f"Notes ✨ {token} and {token}. Review orchard. PIN: 0581"
    sent = json.dumps([{"role": "user", "content": text}]) if wrapped else text

    @_local
    def detector(value):
        assert value == text.replace(token, SECRET)
        start = value.index("Review")
        return [(start, start + 6)]

    result, masked = check_reply(HUMAN, "r1", sent, text, vault, ner=detector,
                                 private_terms=("orchard",), include_masked=True)
    assert masked == f"Notes ✨ {token} and {token}. [REDACTED] [REDACTED]. PIN: [REDACTED]"
    assert result["answer"] == masked.replace(token, SECRET)


@pytest.mark.parametrize("role,extra", [("user", " new"), ("assistant", ""), ("tool", "")])
def test_only_unchanged_user_messages_allow_context(role, extra):
    vault = FakeVault()
    token = mask_prompt(HUMAN, "r1", SECRET, [], vault)
    text = f"{token} private"
    sent = json.dumps([{"role": role, "content": text}])

    @_local
    def detector(value):
        assert SECRET not in value and token not in value
        return [(value.index("private"), len(value))]

    result = check_reply(HUMAN, "r1", sent, text + extra, vault, ner=detector)
    assert result["answer"] == f"{SECRET} [REDACTED]"


def test_agent_never_resolves_token_for_context(monkeypatch):
    agent = SimpleNamespace(capabilities={"submit"})
    vault = FakeVault()
    token = mask_prompt(agent, "r1", SECRET, [], vault)
    monkeypatch.setattr(vault, "restore", lambda *a, **kw: pytest.fail("agent attempted reveal"))

    @_local
    def detector(value):
        assert SECRET not in value and token not in value
        return ()

    assert check_reply(agent, "r1", token, token, vault, ner=detector)["answer"] == token


def test_expiry_during_inference_cannot_leak_to_response_or_memory():
    vault = FakeVault()
    token = mask_prompt(HUMAN, "r1", SECRET, [], vault)

    @_local
    def detector(value):
        assert value == SECRET
        vault.values.clear()
        return ()

    result = check_reply(HUMAN, "r1", token, token, vault, ner=detector,
                         remember=lambda *_: pytest.fail("expired token stored"))
    assert result == {"answer": token, "kavach_verification": {"state": "masked_unavailable"}}
    with pytest.raises(GatewayError, match="unapproved_reply_placeholder"):
        check_reply(HUMAN, "r1", "", token, vault, ner=detector)


def test_echo_intersections_repeat_and_cross_token_edges():
    vault = FakeVault()
    token = mask_prompt(HUMAN, "r1", SECRET, [], vault)
    text = f"x{token}y / " * 128

    @_local
    def detector(value):
        width = len(SECRET) + 5
        return [(n, n + width - 3) for n in range(0, len(value), width)]

    result, masked = check_reply(HUMAN, "r1", text, text, vault, ner=detector, include_masked=True)
    assert masked == f"[REDACTED]{token}[REDACTED] / " * 128
    assert result["answer"] == masked.replace(token, SECRET)
