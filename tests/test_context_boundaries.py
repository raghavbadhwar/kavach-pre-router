"""Public scheduling context and private fields through the masking round trip."""
from types import SimpleNamespace

import pytest

from kavach_prerouter.codex_privacy import check_reply, mask_prompt, _field_label
from kavach_prerouter.local_ner import _scheduled_counts
from tests.test_context_privacy import FakeVault


@pytest.mark.parametrize("label,value", [
    ("ZIP code", "02139-4567"), ("Postal code", "K1A 0B1"),
    ("Eye colour", "dark brown"), ("Height", "5 feet 9 inches"),
    ("Stature", "157 cm"), ("Height", "5' 8\""),
])
def test_profile_fields_hidden_in_both_directions(label, value):
    vault = FakeVault()
    scope = SimpleNamespace(capabilities={"reveal"})
    text = f"{label}: {value}."
    sent = mask_prompt(scope, "r", text, [], vault)
    assert value not in sent
    assert check_reply(scope, "r", sent, sent, vault)["answer"] == text
    assert check_reply(scope, "r", sent, text, vault)["answer"] == f"{label}: [REDACTED]."


def test_keep_only_whole_operational_duration_predictions():
    text = "Respond within 14 days. Age: 14 days."
    assert _scheduled_counts(text, [(15, 17), (15, 22), (29, 36)]) == ((29, 36),)
    assert _scheduled_counts(text, [(0, 22)]) == ((0, 22),)
    assert _scheduled_counts("Age in 14 days", [(7, 14)]) == ((7, 14),)
    assert _scheduled_counts("Respond in 14 May", [(11, 13)]) == ((11, 13),)


def test_field_name_evidence_bound_to_the_issued_token():
    vault = FakeVault()
    scope = SimpleNamespace(capabilities={"reveal"})
    text = 'field,value\nusername,"alice42"\nVIN,"1FABC23D9XB123456"'
    sent = mask_prompt(scope, "r", text, [], vault)
    assert "VIN" in sent and "1FABC" not in sent
    assert check_reply(scope, "r", sent, sent, vault)["answer"] == text
    for kwargs in ({"private_terms": ["VIN"]}, {"ner": lambda s: [(s.index("VIN"), s.index("VIN")+3)]}):
        assert "VIN" not in check_reply(scope, "r", sent, sent, vault, **kwargs)["answer"]
    assert _field_label('VIN: ', 'A', 'VIN: B') is None
    assert _field_label('Alice: ', 'A', 'Alice: A') is None
