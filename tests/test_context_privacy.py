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
