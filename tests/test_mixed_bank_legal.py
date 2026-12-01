import json

import pytest

from kavach_prerouter.policy import Policy, ReviewRequired


def project(source, domain, task):
    return json.loads(Policy.from_env().project(source, domain, task))


def test_mixed_payroll_inflow_and_loan_outflows_keep_value_direction():
    source = (
        "हर month तनख़्वाह से account में INR 77200 आते हैं। "
        "The existing loan हर महीने खाते से ₹4100 debit करता है। "
        "Renewal आवेदन में every माह ₹7800 की नई debit दर्ज हुई।"
    )
    assert project(source, "banking", "affordability") == {
        "currency": "INR", "monthly_income": 77200, "existing_payment": 4100, "proposed_payment": 7800,
    }
    assert project(source, "banking", "payment-summary") == {"currency": "INR", "proposed_payment": 7800}


def test_mixed_completed_registry_action_and_response_obligation_keep_date_roles():
    source = (
        "रजिस्ट्री ने याचिका को 17 February 2032 पर docketed किया। "
        "The operative निर्देश gives the respondent through 18 March 2032 to reply."
    )
    assert project(source, "legal", "deadline") == {"filing_date": "2032-02-17", "deadline_date": "2032-03-18"}
    assert project(source, "legal", "filing-status") == {"filing_date": "2032-02-17"}


@pytest.mark.parametrize("source", [
    "रजिस्ट्री ने draft याचिका को 17 February 2032 पर docketed किया।",
    "रजिस्ट्री ने another party की याचिका को 17 February 2032 पर docketed किया।",
    "रजिस्ट्री ने दूसरी party की याचिका को 17 February 2032 पर docketed किया।",
    "रजिस्ट्री ने याचिका को 17 February 2032 तक docketed किया।",
    "रजिस्ट्री ने याचिका पर 17 February 2032 को staffing सलाह दी।",
])
def test_mixed_registry_verbs_hold_draft_other_party_or_inexact_time(source):
    with pytest.raises(ReviewRequired):
        project(source, "legal", "filing-status")


def test_mixed_payroll_tax_cannot_fill_income():
    source = (
        "हर month तनख़्वाह पर कर INR 77200 है। "
        "Current payment INR 4100. Proposed payment INR 7800."
    )
    with pytest.raises(ReviewRequired):
        project(source, "banking", "affordability")


def test_other_mixed_borrower_cannot_supply_proposed_payment():
    with pytest.raises(ReviewRequired):
        project("The proposal for another आवेदक हर month asks for INR 7800 का debit।",
                "banking", "payment-summary")
