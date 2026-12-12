"""Fictional phone and SSN presentation checks."""

import pytest

from kavach_prerouter.contact_spans import spans


@pytest.mark.parametrize("value", [
    "000-12-3456", "000 12 3456", "000.12.3456", "000123456", "000\u201112\u20113456",
    "(02) 5550 0123", "(03).5550-0124", "080.5550.0125", "08055500125",
    "2025550123", "202 555.0123", "(202) 555-0123", "1-202-555-0123",
    "+1 (202) 555-0123 ext. 241", "202.555.0123x123", "(202)555-0123 #91",
    "+44 (0)20 7946 0123", "0044 20 7946 0123", "020 7946 0123",
    "+33\u202f1\u202f99\u202f00\u202f00\u202f01", "07700 900123", "+12025550123",
])
def test_complete_span_preserves_offsets(value):
    lead = "Résumé — "
    assert (len(lead), len(lead + value)) in spans(lead + value + ". Check.")


def test_contextual_local_and_multiple():
    text = "Call me at 555-0123 ext 9 or dial 5550198."
    assert [text[a:b] for a, b in spans(text)] == ["555-0123 ext 9", "5550198"]


@pytest.mark.parametrize("text", [
    "Monday 2026-05-15 09:15:00", "Item SKU123456789A", "Price $123,456.78",
    "Version 1.2.3, file 1234567", "Batch 1234 5678 9012", "Ref 001234567891.",
    "Invoice 000-12\n3456", "Quarter 2026/01/30", "Queue 99999999", "9" * 65536,
])
def test_neutral_controls(text):
    assert not list(spans(text))
