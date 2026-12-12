"""Source offsets, neutral text and reply behavior for contextual credentials."""
from types import SimpleNamespace

import pytest

from kavach_prerouter import credential_spans, credential_verifier
from kavach_prerouter.codex_privacy import check_reply, mask_prompt
from kavach_prerouter.errors import GatewayError
from tests.test_context_privacy import FakeVault


@pytest.mark.parametrize("template,secret", [
    ("Password of {} stored locally.", "Hazel98$"),
    ("| Access code            | {} |", "Quill94!"),
    ("{} is your new temporary CVV for the account.", "007"),
    ("CCV: {}", "204"),
    ("cardCVV: {}", "620"),
    ("session_id = {}", "exampleToken"),
    ("csrf_token: {}", "exampleToken"),
    ("Card ending with {}.", "927"),
    ("Provide the {} code to connect.", "5214"),
    ("{} is required to verify the payment.", "309"),
    ("4111111111111111 along with {}", "145"),
    ("4111 1111 1111 1111, issued by Demo and {}.", "840"),
    ("The HTTP cookie identifier was {} for this login.", "sid=demo123"),
    ("Cookie: `{}`.", "lang=en; Max-Age=501; HttpOnly; Secure"),
    ("A stored {} preserves preferences.", "layout=small; Path=/; SameSite=Strict;"),
    ("The session {}", "csrf_token=example098"),
    ("The browser stored {} in the jar.", "demo=ok; Expires=Sun, 10 May 2020 00:00:00 GMT; Path=/"),
])
def test_complete_secret_round_trip(template, secret):
    text = template.format(secret) + "\nShip 48 packages."
    assert secret in {text[a:b] for a, b in credential_spans.spans(text)}
    vault = FakeVault()
    scope = SimpleNamespace(capabilities={"reveal"})
    sent = mask_prompt(scope, "case", text, [], vault)
    assert secret not in sent and "Ship 48 packages" in sent
    assert check_reply(scope, "case", sent, sent, vault)["answer"] == text
    assert secret not in check_reply(scope, "case", sent, text, vault)["answer"]


@pytest.mark.parametrize("text,secret", [
    ("File reference ending in 0956 is restricted.", "0956"),
    ("Enter the debit card details, then verify 004.", "004"),
    ("To confirm the OTP, enter 5937 when requested.", "5937"),
    ('{"sessionCookie":"fictional-access"}', "fictional-access"),
    ("Recovery code            | fake_304!", "fake_304!"),
])
def test_compact_secret_boundaries(text, secret):
    assert secret in {text[a:b] for a, b in credential_verifier.spans(text)}


@pytest.mark.parametrize("text", [
    "| User name | Password | Reference |",
    "Cache=warm; workers=4", "Cookie preferences were changed.",
    "Order 123 units and enter 456 where indicated.",
    "File records for the fiscal year ending in 2026.",
    "Verify 503 responses and 404 errors.", "Email templates for 401 errors.",
    "The password policy says to enter 456 characters.",
    "Card reader is limited to 500 units.", "The ratio is 123.45 on the card.",
    "Use 1024 code points in the editor.",
])
def test_ordinary_figures_and_settings(text):
    assert not list(credential_spans.spans(text))
    assert not list(credential_verifier.spans(text))


def test_unlabeled_oversize_cookie_holds():
    with pytest.raises(GatewayError, match="unverified_protected_value"):
        list(credential_spans.spans("t=" + "x" * 513 + "; HttpOnly"))


def test_reverse_code_preserves_next_quantity():
    text = "007 is your new temporary CVV.\nShip 48 packages."
    vault = FakeVault()
    scope = SimpleNamespace(capabilities={"reveal"})
    sent = mask_prompt(scope, "case", text, [], vault)
    assert "007" not in sent and "48 packages" in sent
    assert check_reply(scope, "case", sent, sent, vault)["answer"] == text
