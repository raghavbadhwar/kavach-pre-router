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


@pytest.mark.parametrize("measure", ["Processing fee for the", "Tax on", "Refund against the"])
def test_financial_role_is_not_the_object_of_an_incidental_charge(measure):
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(f"{measure} proposed monthly payment is INR 5230.", "banking", "payment-summary")
