import pytest

from kavach_prerouter.credential_verifier import spans


@pytest.mark.parametrize("source, secret", [
    ("Verify using 8A4P9Bv6pBty.", "8A4P9Bv6pBty"),
    ("👤 Use the temporary ImyxQPZBKJHt to proceed.", "ImyxQPZBKJHt"),
    ("Log in with jane.test and prw3xe28ktUz.", "prw3xe28ktUz"),
    ("[ab8pq46xyTz] expires soon", "ab8pq46xyTz"),
])
def test_opaque_value_offsets(source, secret):
    assert [source[a:b] for a, b in spans(source)] == [secret]


@pytest.mark.parametrize("source", [
    "Verify the temporary password requirements.",
    "Sign in using CustomerPortal2024.",
    "Access the MonthlyUsageReport and model A123456789.",
    "Ship 280 packages to dock 3.",
    "Use a temporary 12-character mixed-case password.",
    "An ordinary reference is ORD-1234-XX.",
    "Verify credentials " + "z" * 80 + " ImyxQPZBKJHt.",
])
def test_public_text(source):
    assert not list(spans(source))


@pytest.mark.parametrize("text,value", [
    ("APP_REFRESH_TOKEN='two words #45'", "two words #45"),
    ("**Client secret:** `my sample!`", "my sample!"),
    ("| OTP | 042518 |", "042518"),
    ('{"authToken":"synthetic/pass"}', "synthetic/pass"),
])
def test_explicit_fields(text, value):
    assert value in [text[a:b] for a, b in spans(text)]


@pytest.mark.parametrize("text,secret", [
    ("Enter c@noe?8.0 as your password.", "c@noe?8.0"),
    ("Passphrase was “four other ordinary words”.", "four other ordinary words"),
    ("Temporary password (synonym).", "synonym"),
    ("Set ‘test’ as the temporary PIN.", "test"),
])
def test_unusual_wrapping(text, secret):
    from kavach_prerouter.credential_spans import spans as protected
    assert any(secret in text[a:b] for a, b in protected(text))


def test_approved_markdown_preserves_delimiters():
    from kavach_prerouter.codex_privacy import check_reply, mask_prompt
    from kavach_prerouter.security import Scope
    from tests.test_context_privacy import FakeVault

    scope = Scope("demo", "case", "session", domain="privacy", task="assist", capabilities={"reveal"})
    vault = FakeVault()
    text = "Change the passphrase to `one fictional example` before noon."
    masked = mask_prompt(scope, "fixture", text, [], vault)
    assert "fictional" not in masked
    assert check_reply(scope, "fixture", masked, masked, vault)["answer"] == text


@pytest.mark.parametrize("text,secret", [
    ("Passphrase = forest wind cloud\nOwner: demo", "forest wind cloud"),
    ("The OTP for account access was 323 111.", "323 111"),
    ("Admin password – gr@pe13!in\nRetries 9", "gr@pe13!in"),
])
def test_credential_boundaries(text, secret):
    from kavach_prerouter.credential_spans import spans as protected
    assert secret in [text[a:b] for a, b in protected(text)]
