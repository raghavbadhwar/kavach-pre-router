import pytest

from kavach_prerouter.profile_spans import spans


@pytest.mark.parametrize("text,private", [
    ("She is a registered nurse.", "registered nurse"),
    ("Patient identifies as non-binary.", "non-binary"),
    ("My native language is Spanish.", "Spanish"),
    ("Age: 43 years", "43 years"),
    ("DOB on file, lives in Santa Fe.", "Santa Fe"),
    ("Mail to Boston, MA 02108, USA.", "MA 02108, USA"),
    ("He charged ₱875.50k yesterday.", "875.50k"),
    ("Transfer to 87654321.", "87654321"),
    ("Paid using Visa card ending in 5423.", "Visa"),
])
def test_evidence_in_source_offsets(text, private):
    assert private in {text[a:b] for a, b in spans(text)}


@pytest.mark.parametrize("text", [
    "Copy black ink on white paper.",
    "Hire a software developer for this project.",
    "Compare savings account options.",
    "Order two female connectors.", "Review within 3 days.",
    "The voltage is 12 volts.", "Discover the benefits of faster transactions.",
])
def test_keep_instructions(text):
    assert not list(spans(text))
