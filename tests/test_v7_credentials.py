"""Source offsets, neutral text and reply behavior for contextual credentials."""
from types import SimpleNamespace

import pytest

from kavach_prerouter import credential_spans, credential_verifier
from kavach_prerouter.codex_privacy import check_reply, mask_prompt
from kavach_prerouter.errors import GatewayError
from tests.test_context_privacy import FakeVault


@pytest.mark.parametrize("template,secret", [
    ("The password on this terminal is {}. Confirm it.", "Willow8!Gym"),
    ("Note: {} was our spare laptop password.", "river_glass"),
    ("{} is the guest access token.", "Test89!123"),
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
    ("Code on card 4111111111111111 is {}.", "057"),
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
    "What is the device password?", "Here is our password policy.",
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


@pytest.mark.parametrize("text,secret", [
    ("Sign in using rPazeMvXyoQt before noon.", "rPazeMvXyoQt"),
    ("Rotate KmXZDRWTaVPn for security reasons.", "KmXZDRWTaVPn"),
    ("Alias example@demo.invalid is paired with ZGqRNyOwudsV.", "ZGqRNyOwudsV"),
])
def test_mixed_case_without_digits_needs_a_nearby_authentication_cue(text, secret):
    assert secret in [text[a:b] for a, b in credential_verifier.spans(text)]
    assert not list(credential_verifier.spans("Build " + secret + " completed."))


@pytest.mark.parametrize("text", [
    "Personal details include 835069429, 041.",
    "Sensitive information may contain 6484 or 057.",
    "OTP choices are 2025 or 2026.",
])
def test_sensitive_code_pairs_preserve_separators(text):
    spans = list(credential_verifier.spans(text))
    assert len(spans) == 2
    first, second = spans
    assert all(text[a:b].isdecimal() for a, b in spans)
    assert text[first[1]:second[0]] in (", ", " or ")


@pytest.mark.parametrize("text", [
    "Report 6284 or 351 units by Friday.",
    "Sensitive data policy for 2023 and 2024.",
    "Confidential records include 8012 or 411 entries.",
    "Use 6138, 877 and 314 for this exercise.",
    "Register with FileSyncPro or OurAppSuitePro.",
    "Sign up for FastApiSDKPro and LoginPortalDemo.",
    "Security policy enables WidgetLabPro.",
])
def test_public_product_names_and_quantities(text):
    assert not list(credential_verifier.spans(text))


def test_card_confirmation_pronouns():
    text = "Use 4111111111111111 and its 094. Reorder 120 units."
    assert [text[a:b] for a, b in credential_spans.spans(text)] == ["094"]


@pytest.mark.parametrize("text,code", [
    ("For card 4111111111111111 please confirm your valid 093.", "093"),
    ("Your billing was routed via 561.", "561"),
    ("The card issuer rejected this route via 482 credits.", "482"),
])
def test_short_code_in_billing_context(text, code):
    assert code in {text[a:b] for a, b in credential_verifier.spans(text)}


def test_code_before_card_preserves_instruction():
    text = "Verify 206 for card 4111 1111 1111 1111; deliver 120 units."
    assert "206" in {text[a:b] for a, b in credential_spans.spans(text)}


@pytest.mark.parametrize("text", [
    "Billing is guaranteed through 2035.",
    "The payment was made using 500 credits.",
    "Subscription payments through 122.50 are allowed.",
    "The issuer requests payment via 500 units.",
    "For a debit card, provide the correct 400 pages.",
    "Select 450 of the new models.",
])
def test_public_quantities_near_payment_terms(text):
    assert not list(credential_verifier.spans(text))
    assert not list(credential_spans.spans(text))
