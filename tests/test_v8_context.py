"""Separate personal attributes from ordinary instructions in English."""
import pytest

from kavach_prerouter import attribute_spans, financial_spans, profile_spans
from kavach_prerouter.codex_privacy import mask_prompt, source_entities
from kavach_prerouter.protection import analyze_text
from kavach_prerouter.security import Scope
from tests.test_context_privacy import FakeVault


@pytest.mark.parametrize("text,expected", [
    ("The donor needs compatible O+ plasma.", ["O+"]),
    ("Platelets for AB− recipients.", ["AB−"]),
    ("He joined the Human Resources department.", ["Human Resources"]),
    ("Our son turned 16 today.", ["16"]),
    ("A 23-year-old patient.", ["23-year-old"]),
    ("Meet at half past seven tomorrow.", ["half past seven"]),
    ("Arrival time: quarter to nine pm.", ["quarter to nine pm"]),
    ("He scored A+ at school.", []),
    ("Our 5-year-old laptop needs a new display.", []),
    ("The child is 15 minutes late.", []),
    ("The patient's stay is 8 days.", []),
    ("Ship at most half a million units.", []),
    ("We spent a quarter to five million dollars.", []),
    ("The old team joined our project.", []),
])
def test_specific_profile_cues(text, expected):
    assert [text[a:b] for a, b in attribute_spans.spans(text)] == expected


@pytest.mark.parametrize("network", ["american_express", "diners-club", "RuPay", "DANKORT", "Master Card"])
def test_payment_context_is_required(network):
    field = f"Card issued by {network}."
    text = f"Purchase using your {network} card."
    assert network in {field[a:b] for a, b in financial_spans.spans(field)}
    assert network in {text[a:b] for a, b in profile_spans.spans(text)}
    assert not list(profile_spans.spans(f"Which regions support {network}?"))


def test_full_name_header_is_public_but_sensitive_declarations_win():
    text = "Full name: Alex Example"
    assert (0, 4) not in analyze_text(text, structural=True).ranges
    forced = mask_prompt(None, "job", text, ["Full"], FakeVault())
    assert "Full" not in forced


def test_public_imperative_does_not_override_private_labels_or_longer_detector_hits():
    scope = Scope("demo", "example", "case", domain="privacy", task="assist", policy="ONPREM_ONLY")

    def detect(text):
        return [(0, 4), (0, 10), (5, 7)]

    detect.source_context = True
    source = "Book 18 visits."
    assert source_entities(scope, source, detect) == [(0, 10), (5, 7)]
    assert source_entities(scope, "Book 18 private names.", detect) == detect("")
    masked = mask_prompt(scope, "demo", source, ["Book"], FakeVault())
    assert "Book" not in masked


@pytest.mark.parametrize("text,value", [
    ("The patient is 48 years and needs a follow-up.", "48 years"),
    ("She is 31 years old.", "31 years"),
    ("His height is 5 feet 8 inches.", "5 feet 8 inches"),
    ("Recorded height: 6 ft 1 in.", "6 ft 1 in"),
    ("Her primary language: Spanish and French.", "Spanish and French"),
    ('{"jobArea": "Community Outreach"}', "Community Outreach"),
    ("She is from the Human Resources unit.", "Human Resources"),
    ("Contact the vendor McBride, Lee and O’Neil.", "McBride, Lee and O’Neil"),
    ("Thanks for choosing Reed, Park & Woods.", "Reed, Park & Woods"),
])
def test_employee_patient_and_partner_records(text, value):
    assert value in [text[a:b] for a, b in attribute_spans.spans(text)]


@pytest.mark.parametrize("text", [
    "Service lasts 18 years.", "The board is 5 feet 8 inches long.",
    "She is 2 years behind on paperwork.", "They work in the research sector.",
    "Write the report in French.", "Choose Red, Green and Blue.",
])
def test_general_records_are_still_usable(text):
    assert not list(attribute_spans.spans(text))
