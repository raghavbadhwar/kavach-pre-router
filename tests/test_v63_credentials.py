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
