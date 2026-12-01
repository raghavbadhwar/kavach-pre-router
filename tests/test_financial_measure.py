import json

import pytest

from kavach_prerouter.policy import Policy, ReviewRequired


@pytest.mark.parametrize("suffix", [
    "every 2 months", "each three months", "हर दो महीने", "bi-monthly",
    "as an annual bonus", "in payroll taxes", "as a one-time bonus",
    "as a processing fee", "शुल्क के रूप में",
])
def test_incompatible_period_or_amount_purpose_cannot_be_turned_into_monthly_payment(suffix):
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(f"Proposed monthly payment: INR 5230 {suffix}.", "banking", "payment-summary")


@pytest.mark.parametrize("qualification", ["after tax", "net of processing fees", "each month"])
def test_deductions_do_not_override_an_amount_explicitly_given_net(qualification):
    source = f"Monthly income: INR 78200 {qualification}. Existing payment: INR 5700. Proposed payment: INR 5230."
    fields = json.loads(Policy.from_env().project(source, "banking", "affordability"))
    assert fields["monthly_income"] == 78200
