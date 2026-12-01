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


@pytest.mark.parametrize("grant", [
    "स्वामी ने इस रिकॉर्ड के उपयोग की मंजूरी दी है।",
    "Owner ने इस record के उपयोग की मंजूरी दी है।",
])
def test_explicit_unconditional_mixed_scoped_grant_can_accompany_current_facts(grant):
    source = f"{grant}\nProposed payment: INR 7250."
    assert json.loads(Policy.from_env().project(source, "banking", "payment-summary"))["proposed_payment"] == 7250


@pytest.mark.parametrize("restriction", [
    'The record owner wrote: “I have withdrawn approval for use of this record.”',
    'Private note: “I withdrew authorization for this entire record.”',
    'Owner consent: “suspended.”',
])
def test_document_restrictions_cannot_disappear_with_a_quoted_statement(restriction):
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(restriction + "\nProposed payment: INR 7250.", "banking", "payment-summary")


@pytest.mark.parametrize("private_global", [
    "Private note: स्वामी ने पूरे रिकॉर्ड के उपयोग की अनुमति रद्द कर दी है।",
    "गोपनीय टिप्पणी: पूरे record के उपयोग का approval वापस लिया।",
    "गोपनीय टिप्पणी: इस पूरी फ़ाइल को इस्तेमाल करने की मंजूरी वापस ली।",
])
def test_private_sidebar_can_record_an_entire_file_withdrawal(private_global):
    with pytest.raises(ReviewRequired):
        Policy.from_env().project("Proposed payment: INR 7250. " + private_global, "banking", "payment-summary")


def test_detached_old_consent_does_not_narrow_a_distinct_current_record():
    text = ("## Historical record\nThe custodian withdrew approval for the original draft.\n"
            "## Current terms\nProposed payment: INR 7250.")
    assert json.loads(Policy.from_env().project(text, "banking", "payment-summary"))["proposed_payment"] == 7250


@pytest.mark.parametrize("declaration", [
    "> Owner handling note\n> Purpose: affordability",
    "> Owner handling note\n> > Authority status: suspended",
    "- **Permitted purpose:** affordability",
    "| Purpose | affordability |",
    "| Authorization status | withdrawn |",
    "Authority status: suspended.",
    "स्वीकृति स्थिति： रद्द",
    "Authority status:",
    "Scope: reviewer only.",
])
def test_formatted_or_explicit_authority_limits_require_review(declaration):
    text = f"{declaration}\n\nProposed monthly payment: INR 7625."
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(text, "banking", "payment-summary")


@pytest.mark.parametrize("declaration", [
    "> Owner handling note\n> Purpose: payment-summary",
    "- **Permitted purpose:** payment-summary",
    "| Purpose | payment-summary |",
    "Authority status: granted",
    "स्वीकृति स्थिति： स्वीकृत",
])
def test_scope_rows_describing_the_authenticated_task_do_not_remove_permitted_facts(declaration):
    text = f"{declaration}\n\nProposed monthly payment: INR 7625."
    assert json.loads(Policy.from_env().project(text, "banking", "payment-summary")) == {
        "currency": "INR", "proposed_payment": 7625,
    }


def test_restriction_in_own_historical_table_does_not_limit_the_new_record():
    text = ("## Historical record\n| Purpose | affordability |\n\n"
            "## Approved terms\nProposed payment: INR 7625.")
    assert json.loads(Policy.from_env().project(text, "banking", "payment-summary"))["proposed_payment"] == 7625
