"""Synthetic compact-profile checks for complete values and public controls."""

import pytest

from kavach_prerouter.financial_spans import spans


@pytest.mark.parametrize(("text", "private"), [
    ("Paid ₦4,500.25 yesterday.", "₦4,500.25"),
    ("Total US$ 45.90", "US$ 45.90"),
    ("Invoice for 1.250,00 EUR.", "1.250,00 EUR"),
    ("Balance 22 Canadian dollars.", "22 Canadian dollars"),
    ("Account no. 123456-789012", "123456-789012"),
    ("Card issued by MasterCard.", "MasterCard"),
    ("PIN is 0742.", "0742"),
    ("CVV provided (008)", "008"),
    ("4532015112830366 and 029.", "029"),
    ("Sign in using TvTkffBHuMOp.", "TvTkffBHuMOp"),
    ("Use 6Pp34Qtz7AzT.", "6Pp34Qtz7AzT"),
])
def test_complete_private_value(text, private):
    assert [text[a:b] for a, b in spans(text)] == [private]


@pytest.mark.parametrize("text", [
    "Convert USD to British pounds.",
    "Ship 1800 boxes in 3 days, 7% damaged.",
    "Require a 4-digit PIN or a passcode of 8 characters.",
    "Discover how to renew your visa.",
    "InvoicePaidToday2024 for ORD-123456",
    "The agent won 3 games.",
])
def test_public_values(text):
    assert not list(spans(text))
