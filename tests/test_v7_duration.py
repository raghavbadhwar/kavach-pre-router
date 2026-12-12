"""Only narrow local operational settings may override a compact NER span."""
from dataclasses import replace
import re

import pytest

from kavach_prerouter.assist_context import Context
from kavach_prerouter.assist_policy import AssistPolicy
from kavach_prerouter.codex_privacy import check_reply, mask_prompt, source_entities
from kavach_prerouter.security import Scope
from tests.test_context_privacy import FakeVault

LOCAL = Scope("demo", "case", "session", domain="privacy", task="assist", capabilities={"reveal"})


def compact(text):
    return [m.span() for m in re.finditer("four|23 minutes", text)]


compact.source_context = True


@pytest.mark.parametrize("text", [
    "Age: 23 minutes",
    "Patient retention: four years",
    "Timeout: 23 minutes after birth",
    "Timeout: 23 minutes\nAge: 23 minutes",
    "Retention: four years, policy ABC",
])
def test_personal_and_ambiguous_durations_are_still_protected(text):
    assert list(compact(text))[-1] in source_entities(LOCAL, text, compact)


def test_only_compact_local_assistant_and_exact_quantity():
    text = "Session timeout: 23 minutes"
    for scope in (replace(LOCAL, policy="CLOUD_ALLOWED"), replace(LOCAL, task="other")):
        assert source_entities(scope, text, compact) == compact(text)
    assert source_entities(LOCAL, text, lambda t: compact(t)) == compact(text)

    def longer(t):
        return [(0, len(t))]
    longer.source_context = True
    assert source_entities(LOCAL, text, longer) == longer(text)


def test_explicit_private_terms_and_reply_checks_still_win(tmp_path):
    path = tmp_path / "policy"
    path.write_text('{"schema_version":1,"applications":["demo"],"local_model":"local"}')
    path.chmod(0o600)
    policy = AssistPolicy.load(path)
    vault = FakeVault()
    text = "Email: record@fixture.invalid\nTimeout: 23 minutes\nLog retention: four years"
    context = Context(policy, vault, LOCAL, [text], compact)
    masked = mask_prompt(LOCAL, "release", text, [], vault, extra_spans=context.spans(text, False))
    assert "record@fixture.invalid" not in masked and "23 minutes" in masked and "four years" in masked
    restored = check_reply(LOCAL, "release", masked, masked, vault, ner=compact)
    assert restored["answer"] == text
    changed = check_reply(LOCAL, "release", masked, "Timeout: 23 minutes", vault, ner=compact)
    assert "23 minutes" not in changed["answer"]
    forced = Context(replace(policy, private_terms=("23 minutes",)), vault, LOCAL, [text], compact)
    assert compact(text)[0] in forced.spans(text, False)
