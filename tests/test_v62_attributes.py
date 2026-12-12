"""Positive examples and nearby public language for English profile spans."""
import pytest

from kavach_prerouter.attribute_spans import spans


@pytest.mark.parametrize(("source", "values"), [
    ('{"jobTitle":"Quality Assurance Specialist"}', {"Quality Assurance Specialist"}),
    ("**Employment status:** self-employed", {"self-employed"}),
    ("My preferred language: Danish and English", {"Danish and English"}),
    ("Dear Principal Data Engineer,", {"Principal Data Engineer"}),
    ("Your new Senior Sales Manager is joining.", {"Senior Sales Manager"}),
    ("Age: 52 years", {"52 years"}),
    ("DOB: 6/87", {"6/87"}),
    ("She identifies as white.", {"white"}),
    ("Dr.Ames identifies as gender variant.", {"Dr.", "gender variant"}),
    ("She lives in San Luis County, CA, USA.", {"San Luis County", "CA, USA"}),
    ("🌐 City: São José", {"São José"}),
])
def test_source_coordinates(source, values):
    assert {source[a:b] for a, b in spans(source)} == values


@pytest.mark.parametrize("source", [
    "Hire a Senior Software Engineer for this project.",
    "Order male to female adapters.",
    "Review West County maps.",
    "Copy black ink on white paper.",
    "State: pending",
    "Send instructions in English.",
    "Review within 3 days.",
    "Job Title | Department | Role",
    "Our March report needs three tables.",
    "The target age of the machine is 42.",
    "DOB: 12/31/1990",  # full dates are handled by the date detector
])
def test_no_unrelated_or_partial_spans(source):
    assert list(spans(source)) == []
