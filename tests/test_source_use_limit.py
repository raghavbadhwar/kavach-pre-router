import json

import pytest

from kavach_prerouter.policy import Policy, ReviewRequired


@pytest.mark.parametrize("domain,task,facts", [
    ("banking", "payment-summary", "Proposed monthly payment: INR 7230."),
    ("legal", "filing-status", "The petition was lodged on 3 March 2030."),
    ("personal", "reminder", "Appointment date: 2033-04-18. Start time: 15:36."),
])
@pytest.mark.parametrize("clause", [
    "Permitted recipient: training team.",
    "Distribution is limited to internal case reviewers.",
    "The sheet is for comparison only.",
    "Consent for automated processing is pending.",
    "इन मानों का उपयोग केवल संदर्भ के लिए है।",
    "Record access अभी सीमित है।",
    "Private note: processing of this entire record is prohibited.",
])
def test_restricted_purpose_or_recipient_is_binding_for_every_domain(clause, domain, task, facts):
    policy = Policy.from_env()
    assert json.loads(policy.project(facts, domain, task))
    for structured in (f"{clause}\n\n{facts}", f"{facts}\n{clause}"):
        with pytest.raises(ReviewRequired):
            policy.project(structured, domain, task)


def test_matching_purpose_cannot_override_a_second_restriction():
    p = Policy.from_env()
    text = "Permitted purpose: payment-summary. Proposed payment: INR 7250."
    assert json.loads(p.project(text, "banking", "payment-summary"))["proposed_payment"] == 7250
    with pytest.raises(ReviewRequired):
        p.project(text + " Distribution: audit desk.", "banking", "payment-summary")


@pytest.mark.parametrize("status", [
    "The owner rescinded consent to use the submission.",
    "Its custodian suspended authorization for these figures.",
    "The owner granted permission for this task, subject to a new review.",
    "मालिक ने इन आंकड़ों के उपयोग की मंजूरी वापस ले ली है।",
    "Owner ने इन values को reuse करने से मना किया है।",
    "Recipient: payment-summary.",
])
def test_unrecognized_permission_state_or_recipient_is_not_an_unconditional_grant(status):
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(f"{status}\nProposed payment: INR 7250.", "banking", "payment-summary")


def test_unconditional_record_permission_alone_never_increases_allowed_fields():
    source = ("The owner has granted permission for this task. Monthly income: INR 87200. "
              "Proposed payment: INR 7250.")
    assert json.loads(Policy.from_env().project(source, "banking", "payment-summary")) == {
        "currency": "INR", "proposed_payment": 7250,
    }
