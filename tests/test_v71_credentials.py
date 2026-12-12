"""Bounded authentication-context checks on synthetic records."""
import pytest

from kavach_prerouter.credential_spans import spans
from kavach_prerouter.errors import GatewayError


@pytest.mark.parametrize("text,secret", [
    ("**CVC number**: 018", "018"),
    ("The CVV code assigned was 437.", "437"),
    ("**PIN value:** 9822", "9822"),
    ("4111111111111111, protected with a 0831.", "0831"),
    ("4111111111111111 and enter 418 to verify.", "418"),
    ("DEMOZZ00, 450, 7381", "450"),
    ("🌐 ref=sample|src=trial|key=fiction; Path=/; Secure", "ref=sample|src=trial|key=fiction; Path=/; Secure"),
])
def test_complete_source_ranges(text, secret):
    assert secret in {text[a:b] for a, b in spans(text)}


@pytest.mark.parametrize("text", [
    "quantity, 240, 2026", "DEMOZZ00, 112 orders", "Enter 850 items.",
    "access=read|count=200", "Billed 4111111111111111 and use 320 boxes.",
    "PIN number format is 4 digits.",
])
def test_neutral_controls(text):
    assert not list(spans(text))


def test_oversize_cookie_holds():
    with pytest.raises(GatewayError, match="unverified_protected_value"):
        list(spans("ref=sample|src=" + "x" * 512 + "; Path=/"))


def test_pipe_field_does_not_swallow_session_key():
    text = "flag=on|csrf_token=fictional"
    assert "csrf_token=fictional" in {text[a:b] for a, b in spans(text)}
