"""Explicit password and signed cookie boundaries in fictional records."""

from types import SimpleNamespace

import pytest

from kavach_prerouter import credential_spans, field_spans
from kavach_prerouter.codex_privacy import check_reply, mask_prompt
from tests.test_context_privacy import FakeVault


@pytest.mark.parametrize("template,secret", [
    ("I chose a stronger password and it is {}. Keep it safe.", "Lichen9412!"),
    ("Please clear the cookies (for example, {}) before signing in.", "client_mode=xyz43"),
    ("Use cookies (e.g., {}) for this browser.", "tracking_sample=sample42"),
    ("Store {} in an isolated test.", "visitor=GA1.1.12345678.0000012345"),
    ("The test export lists {} under a custom key.", "sample=eyJfictional0.eHl6.invalid_signature"),
])
def test_secret_offsets_and_local_roundtrip(template, secret):
    text = template.format(secret) + "\nShip 23 units."
    assert secret in {text[a:b] for a, b in credential_spans.spans(text)}
    vault = FakeVault()
    scope = SimpleNamespace(capabilities={"reveal"})
    masked = mask_prompt(scope, "demo", text, [], vault)
    assert secret not in masked and "23 units" in masked
    assert check_reply(scope, "demo", masked, masked, vault)["answer"] == text


@pytest.mark.parametrize("header", ["Password Hash", "hashed_password", "passwordHash"])
def test_password_hash_column_preserves_public_columns(header):
    text = f"| Queue | {header} | Seats |\n|---|---|---|\n| West | z7!xR5@0 | 24 |"
    assert [text[a:b] for a, b in field_spans.spans(text)] == ["z7!xR5@0"]


@pytest.mark.parametrize("text", [
    "Password guidance says it is important to keep copies secure.",
    "We changed the password. It is October23 today.",
    "Cookies (such as oatmeal) are ready.",
    "cache=warm; retries=4",
    "version=GA1.0.12.3",
    "Password policy says it is 12 characters.",
])
def test_no_unrelated_settings_or_public_prose(text):
    assert not list(credential_spans.spans(text))
