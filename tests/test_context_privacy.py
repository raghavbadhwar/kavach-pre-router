"""Synthetic free-text privacy and history regressions."""

import re
from types import SimpleNamespace

import pytest

from kavach_prerouter.codex_privacy import check_reply, mask_prompt
from kavach_prerouter.errors import GatewayError


class FakeVault:
    def __init__(self):
        self.values = {}

    def apply_plan(self, scope, plan, *, release_id):
        def token(value, _name):
            key = f"<KAVACH_{len(self.values) + 1:032x}>"
            self.values[key] = (scope, release_id, value)
            return key
        return plan.render(token)

    def validate_tokens(self, scope, text, *, release_id):
        for token in re.findall(r"<KAVACH_[0-9a-f]{32}>", text):
            if token not in self.values or self.values[token][:2] != (scope, release_id):
                raise GatewayError(422, "invalid_vault_token")

    def restore(self, scope, text, *, release_id):
        self.validate_tokens(scope, text, release_id=release_id)
        for token, (_, _, value) in self.values.items():
            text = text.replace(token, value)
        return text


def test_contextual_facts_are_masked_on_prompt_and_reply():
    vault = FakeVault()
    scope = SimpleNamespace(capabilities=set())
    text = ("The payment was USD 28471, GBP 9274 and €6342. "
            "The confidential alias is Nightjar. Patient name is Lina Voss. "
            "The revenue is 83652. The public queue has 12 items.")
    masked = mask_prompt(scope, "r1", text, [], vault)
    for value in ("28471", "9274", "6342", "Nightjar", "Lina Voss", "83652"):
        assert value not in masked
    assert "12 items" in masked
    answer = check_reply(scope, "r1", masked, text, vault)["answer"]
    for value in ("28471", "9274", "6342", "Nightjar", "Lina Voss", "83652"):
        assert value not in answer
    assert "12 items" in answer


def test_history_is_scoped_and_extra_spans_use_source_offsets():
    vault = FakeVault()
    scope = SimpleNamespace(capabilities=set())
    first = mask_prompt(scope, "r1", "Secret 8675309", ["8675309"], vault)
    token = re.search(r"<KAVACH_[0-9a-f]{32}>", first).group()
    source = f"Previously {token}; protect orchid."
    start = source.index("orchid")
    result = mask_prompt(scope, "r1", source, [], vault, allow_history=True,
                         extra_spans=[(start, start + 6)])
    assert token in result and "orchid" not in result
    for options, text in [({}, source), ({"allow_history": True}, source + " KAVACH_bad"),
                          ({"allow_history": True, "extra_spans": [(source.index(token), start)]}, source)]:
        with pytest.raises(GatewayError):
            mask_prompt(scope, "r1", text, [], vault, **options)
    with pytest.raises(GatewayError, match="invalid_vault_token"):
        mask_prompt(scope, "different", source, [], vault, allow_history=True)


@pytest.mark.parametrize("source,secret", [
    ("Authorization: Bearer fictional_token_84729", "fictional_token_84729"),
    ("access token is fictional_token_84729", "fictional_token_84729"),
    ('{"api_key":"orchard_4719_secret"}', "orchard_4719_secret"),
    ('{"password":"violet\\u002dharbor\\u002d471"}', "violet\\u002dharbor\\u002d471"),
    ("Created sk-proj-abcdefghijklmnopqrstuvwx1234", "sk-proj-abcdefghijklmnopqrstuvwx1234"),
    ("PIN - 8706 and the CVV is 829", "8706"),
    ('{"otp":"019245"}', "019245"),
    ("CVV is 829. Please check 829.", "829"),
    ("Payment via account number 93218476 tomorrow.", "93218476"),
    ("Use card 4000088844442323", "4000088844442323"),
    ("VIN 1M8GDM9AXKP042788", "1M8GDM9AXKP042788"),
    ("Use the password mockpassword27 today", "mockpassword27"),
    ("New password for the internal portal: sample93X", "sample93X"),
    ("Reach me on +33-61 234 5678.", "+33-61 234 5678"),
    ("Interface 02:42:AC:11:00:02", "02:42:AC:11:00:02"),
    ("Coordinates [47.1234, -122.9876]", "[47.1234, -122.9876]"),
])
def test_credentials_are_masked_on_both_paths(source, secret):
    vault = FakeVault()
    scope = SimpleNamespace(capabilities=set())
    assert secret not in mask_prompt(scope, "r1", source, [], vault)
    assert secret not in check_reply(scope, "r1", "", source, vault)["answer"]


def test_escaped_json_credential_key_is_held_even_with_another_literal_key():
    vault = FakeVault()
    scope = SimpleNamespace(capabilities=set())
    text = '{"password":"firstfake", "api\\u005fkey":"secondfake"}'
    with pytest.raises(GatewayError, match="privacy_review_required"):
        mask_prompt(scope, "r1", text, [], vault)
    assert check_reply(scope, "r1", "", text, vault)["answer"] == "[REDACTED]"


def test_public_key_instruction_is_not_treated_as_credential():
    text = "Read the public key: usage instructions."
    vault = FakeVault()
    scope = SimpleNamespace(capabilities=set())
    assert mask_prompt(scope, "r1", text, [], vault) == text
    assert check_reply(scope, "r1", "", text, vault)["answer"] == text


@pytest.mark.parametrize("private", [
    "Ariel Juniper reported changes to Project Amber Quill",
    "The proposed acquisition is delayed",
    "Avery was diagnosed with asthma",
    "A counselling session is scheduled for June",
    "The records remain under seal",
    "Password: pear_4711 and a copy of pear_4711",
])
def test_private_events_are_concealed_without_swallowing_adjacent_instructions(private):
    vault = FakeVault()
    scope = SimpleNamespace(capabilities={"reveal"})
    source = f"Start here. {private}. Keep the green folder."
    masked = mask_prompt(scope, "task", source, [], vault)
    generated = check_reply(scope, "task", "", source, vault)["answer"]
    for result in (masked, generated):
        assert result.startswith("Start here.") and result.endswith("Keep the green folder.")
        assert private not in result
        assert not any(term in result for term in ("pear_4711", "Juniper", "Amber", "asthma"))
    assert check_reply(scope, "task", masked, masked, vault)["answer"] == source


def test_reply_deduplication_does_not_cross_policy_or_skip_foreign_tokens():
    scope = SimpleNamespace(capabilities=set())
    vault = FakeVault()
    token = mask_prompt(scope, "r1", "a@example.invalid", [], vault)
    text = ("orchard " + token) * 20
    masked = check_reply(scope, "r1", token, text, vault, private_terms=["orchard"])
    assert masked["answer"].count("[REDACTED]") == 20
    assert check_reply(scope, "r1", token, text, vault)["answer"] == text
    with pytest.raises(GatewayError, match="unapproved_reply_placeholder"):
        check_reply(scope, "r1", "", text, vault)
