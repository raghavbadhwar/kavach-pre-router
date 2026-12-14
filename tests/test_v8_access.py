"""Fictional prose, public controls and serialized request checks."""
import json
from types import SimpleNamespace

import pytest

from kavach_prerouter import credential_spans
from kavach_prerouter.codex_privacy import check_reply, mask_prompt
from kavach_prerouter.egress_guard import check_egress
from kavach_prerouter.errors import GatewayError
from tests.test_context_privacy import FakeVault

CASES = [
    ("Do not share your personal 092, 12345 or other identifying information.", "092"),
    ("Card security covers examples like 061.", "061"),
    ("Enable cookies, including example_theme=sample54x.", "example_theme=sample54x"),
    ("A sample_name=demo_104 cookie is set.", "sample_name=demo_104"),
    ("This card 4111111111111111 having 082.", "082"),

    ("Please use a secure QBMNxKwidget for this.", "QBMNxKwidget"),
    ("Use gvzMQbATNQux to secure the document.", "gvzMQbATNQux"),
    ("Confirm your 085 for the recent transaction.", "085"),
    ("The CVV number, which is 071.", "071"),
    ("Enter the access code that was 8304.", "8304"),
    ("Please attach your xXVkLzWTmor_", "xXVkLzWTmor_"),
]


@pytest.mark.parametrize("text,value", CASES)
def test_both_privacy_passes(text, value):
    text += " Keep 34 boxes."
    with pytest.raises(GatewayError, match="egress_privacy_hold"):
        check_egress(json.dumps({"content": text}).encode())
    scope = SimpleNamespace(capabilities={"reveal"})
    vault = FakeVault()
    masked = mask_prompt(scope, "unit", text, [], vault)
    assert value not in masked and "34 boxes" in masked
    check_egress(json.dumps({"content": masked}).encode())
    assert check_reply(scope, "unit", masked, masked, vault)["answer"] == text


@pytest.mark.parametrize("phrase", ["logging into the app using", "sign in with your", "login using"])
def test_protect_paired_values(phrase):
    text = f"Try {phrase} demo.user and alphaXfiction. Retain 15 items."
    assert {"demo.user", "alphaXfiction"} <= {text[a:b] for a, b in credential_spans.spans(text)}


@pytest.mark.parametrize("text", [
    "Secure the QuickBooksOnline account.",
    "Card security training has 125 participants.",
    "Share your personal 100 recommendations.",
    "The vendor has 300 cookies and 35 boxes.",
    "The shift code stops at Example10!",
    "Use AutoSyncManager for payments.",
    "After signing in, compare reports using apples and oranges.",
    "Confirm 241 units for the recent transactions.",
    "The PIN value, which is missing, is required.",
    "The meeting is about 110 or 240 units.",
])
def test_ordinary_prose(text):
    assert not list(credential_spans.spans(text))
    check_egress(json.dumps({"content": text}).encode())


def test_short_code_beside_long_identifier():
    text = "Never share sensitive details such as 081 and 000-00-0000."
    assert "081" in [text[a:b] for a, b in credential_spans.spans(text)]
    partial = text.replace("000-00-0000", "[PRIVATE_2_ab123456]")
    with pytest.raises(GatewayError, match="egress_privacy_hold"):
        check_egress(json.dumps({"content": partial}).encode())
    assert not list(credential_spans.spans("Share details like 100 or 200 units."))


def test_standalone_access_line_includes_trailing_symbol():
    text = "Document record\n  ExampleWord21!\nPlease process 12 requests."
    assert "ExampleWord21!" in [text[a:b] for a, b in credential_spans.spans(text)]
    with pytest.raises(GatewayError, match="egress_privacy_hold"):
        check_egress(json.dumps({"content": text}).encode())
