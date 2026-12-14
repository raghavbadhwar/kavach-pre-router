"""Fictional bank formats must mask in full or stop before a preview."""
import pytest

from kavach_prerouter.errors import GatewayError
from kavach_prerouter.structural_packs import required_values, validated_value, exact_spans
from tests.test_assist_cloud import MODEL, SUBMIT, connected, prepare


@pytest.mark.parametrize("declared,copy", [
    ("Z00010008", "z00010008"),
    ("XY0000000071", "xy0000000071"),
    ("ZZ00 TEST 0000 1111 2222 33", "zz00test00001111222233"),
    ("ZZ00-0000-1111-2222-3333-00", "ZZ00 0000 1111 2222 3333 00"),
    ("ZZ00EXAM0000111122223333444", "ZZ00\u00a0EXAM\u00a00000\u00a01111\u00a02222\u00a03333\u00a0444"),
])
def test_bound_formats_in_review(tmp_path, monkeypatch, declared, copy):
    text = f"Bank account number: {declared}. Confirmation: {copy}. Ship 14 boxes."
    assert validated_value(declared, "bank_account_number") == declared
    assert required_values(text) == {declared}
    assert {text[a:b] for a, b in exact_spans(text, {declared})} == {declared, copy}
    with connected(tmp_path, monkeypatch, reviewed=True) as (api, auth, captures, _, _):
        owner, reviewer = auth(reveal=True), auth(actor="reviewer", reviewer=True)
        held = api.post(SUBMIT, headers=owner, json={"model": MODEL, "prompt": text})
        path, approval, wire = prepare(api, reviewer, held)
        assert declared.encode() not in wire and copy.encode() not in wire
        assert b"Ship 14 boxes" in wire and not captures
        assert api.post(path + "/approve", headers=reviewer, json=approval).status_code == 200
        result = api.post(path + "/assist-dispatch", headers=owner, json=approval)
        assert result.status_code == 200 and captures[0].content == wire
        assert result.json()["choices"][0]["message"]["content"] == "Reply to " + text


@pytest.mark.parametrize("value", [
    "A0000000", "AB0000000001???", "AB0000000001.xyz", "ZZ00 0000 0000 00",
    "ZZ00 00 0000 0000 00", "ZZ00 0000-0000 !", "ZZ00 1111 2222 3333 4444 5555 6666 7777 888",
    "ZZ00 1111 2222 3333 4444 55 0000000", "AB0123456789/ABC", "AA00111122223333-",
])
def test_incomplete_or_ambiguous_declarations_are_still_held(value):
    with pytest.raises(GatewayError, match="unverified_protected_value"):
        required_values(f"Bank account number: {value}.")


def test_reference_boundaries():
    assert not exact_spans("XYZZ00000011112222333344 and ZZ00-0000-1111-2222-3333-44/T", {"ZZ00 0000 1111 2222 3333 44"})


def test_conjunction_does_not_become_part_of_a_grouped_reference():
    text = "ZZ00 1111 2222 3333 and next"
    assert exact_spans(text, {"zz00111122223333"}) == [(0, 19)]
