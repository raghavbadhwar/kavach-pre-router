"""Operational duration predictions must not override privacy evidence."""
from types import SimpleNamespace

import pytest

from kavach_prerouter.codex_privacy import check_reply, mask_prompt
from kavach_prerouter.local_ner import _scheduled_counts
from tests.test_context_privacy import FakeVault


@pytest.mark.parametrize("instruction,duration", [
    ("Plan a shift length of 6 hours for the depot.", "6 hours"),
    ("Queue closed. Please set the service window duration of 20 minutes.", "20 minutes"),
    ("Schedule maintenance window length of 1 day.", "1 day"),
])
def test_keep_only_exact_shift_quantities(instruction, duration):
    start = instruction.index(duration)
    end = start + len(duration)
    wider = (start - 3, end)
    assert _scheduled_counts(instruction, [(start, instruction.index(" ", start)), (start, end), wider]) == (wider,)


@pytest.mark.parametrize("text,value", [
    ("Record a patient's age of 6 hours.", "6 hours"),
    ("Record a shift length of 12 May.", "12"),
    ("Private instruction: record a shift length of 7 hours.", "7 hours"),
    ("Record a shift length of 150 dollars.", "150"),
    ("Record a shift length of 2 hours. PIN: 1581.", "1581"),
    ("Set a shift duration of 8 hours. Employee leave of 8 hours.", "8 hours"),
])
def test_duration_context_does_not_release_other_entities(text, value):
    start = text.rindex(value)
    span = (start, start + len(value))
    assert _scheduled_counts(text, [span]) == (span,)


def test_explicit_sensitive_values_override_scheduling_on_request_and_reply():
    scope = SimpleNamespace(capabilities={"reveal"})
    vault = FakeVault()
    text = "Record a shift duration of 7 hours."
    sent = mask_prompt(scope, "demo", text, ["7 hours"], vault)
    assert "7 hours" not in sent
    reply = check_reply(scope, "demo", sent, text, vault, private_terms=["7 hours"])
    assert "7 hours" not in reply["answer"]
