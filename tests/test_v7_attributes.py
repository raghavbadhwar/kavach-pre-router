import pytest

from kavach_prerouter.attribute_spans import spans


@pytest.mark.parametrize("text,expected", [
    ("👤 Clinical entry, eye colour: hazel. Height 1.71 m.", {"hazel", "1.71 m"}),
    ("Blue eyes. Patient height 5′ 10″.", {"Blue", "5′ 10″"}),
    ("She has been recently laid off.", {"laid off"}),
    ("Age - 42. Blood type: AB+.", {"42", "AB+"}),
    ("I work in the Human Resources department.", {"Human Resources"}),
    ("His DOB is (3/81).", {"3/81"}),
    ("Cis male, blood group is O negative", {"Cis male", "O negative"}),
    ("Cut 40 cm of copper wire. Ship 1.8 m cable.", set()),
    ("Connect male to female plugs. Use a blue pen.", set()),
    ("Team size is 8. Our report is due Monday.", set()),
])
def test_profile_context(text, expected):
    assert {text[a:b] for a, b in spans(text)} == expected


@pytest.mark.parametrize("text,expected", [
    ("Our counsel at Park, Reed & Silva.", "Park, Reed & Silva"),
    ("Firmware tested on Linux, Windows and Android.", None),
    ("This applies to patients 65 years and up.", "65 years"),
    ("The plan runs for 4 years.", None),
    ("Eye-color: grey.", "grey"),
    ("Visit on Thu, 22 May 2025.", "Thu, 22 May 2025"),
    ("Blood group of the donor was confirmed earlier.", None),
    ("Blood type of the donor was determined to be B+.", "B+"),
    ("Their education level is 10th grade.", "10th grade"),
    ("She works in Product Design.", "Product Design"),
    ("Your expertise in managing data is welcome.", None),
])
def test_additional_personal_context(text, expected):
    values = [text[a:b] for a, b in spans(text)]
    assert values == ([expected] if expected else [])
