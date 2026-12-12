import pytest

from kavach_prerouter.attribute_spans import spans


@pytest.mark.parametrize("source,expected", [
    ("She works as a senior data analyst.", {"senior data analyst"}),
    ("My profession is a registered nurse.", {"registered nurse"}),
    ("He was promoted to Principal Security Engineer.", {"Principal Security Engineer"}),
    ("Meet at 9.45 p.m. tomorrow.", {"9.45 p.m."}),
    ("Arrival time: 0630 hrs", {"0630 hrs"}),
    ("Appointment: noon", {"noon"}),
    ("Hire a senior data analyst.", set()),
    ("Expenses dropped by 1200 hours.", set()),
    ("Meet at 5 PM.", {"5 PM"}),
    ("The task runs for 1200 hours.", set()),
    ("Review 900 reports by 1200 units.", set()),
    ("Sell at 9.45 per unit.", set()),
    ("Schedule for 12 hours.", set()),
    ("Arrive at 2360 hours.", set()),
])
def test_contextual_attributes(source, expected):
    assert {source[a:b] for a, b in spans(source)} == expected
