import json

import pytest

from kavach_prerouter.policy import Policy, ReviewRequired


@pytest.mark.parametrize("text,domain,task,expected", [
    ("मासिक salary: ₹85000. current मासिक किस्त: ₹3000. proposed मासिक किस्त: ₹4500.",
     "banking", "affordability",
     {"currency": "INR", "monthly_income": 85000, "existing_payment": 3000, "proposed_payment": 4500}),
    ("| filing की तारीख | 2033-10-02 |\n| reply की अंतिम date | 2033-10-13 |",
     "legal", "deadline", {"filing_date": "2033-10-02", "deadline_date": "2033-10-13"}),
    ("appointment की दिनांक: 2034-02-08. प्रारंभ time: 11:05. visit की अवधि: 32 minutes.",
     "personal", "schedule", {"appointment_date": "2034-02-08", "start_time": "11:05", "duration_minutes": 32}),
])
def test_mixed_typed_labels_bind_only_the_assigned_original_scalars(text, domain, task, expected):
    policy = Policy.from_env()
    assert json.loads(policy.project(text, domain, task)) == expected
    with pytest.raises(ReviewRequired):
        policy.project("This record has not been approved.\n" + text, domain, task)


@pytest.mark.parametrize("text", [
    "current मासिक किस्त: ₹4200.",
    "Proposed replacement for the archived मासिक किस्त: ₹4200.",
    "## Restricted annex\n\nproposed मासिक किस्त: ₹4200.",
    "proposed मासिक किस्त: ₹4200 or ₹4500.",
    "proposed मासिक किस्त: ₹4200 weekly.",
])
def test_wrong_role_private_uncertain_and_nonmonthly_payments_are_held(text):
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(text, "banking", "payment-summary")


@pytest.mark.parametrize("text,domain,task", [
    ("रजिस्ट्री ने दूसरी party की याचिका को 17 February 2032 पर docketed किया।", "legal", "filing-status"),
    ("The proposed payment for the other आवेदक is INR 5200.", "banking", "payment-summary"),
    ("A different रोगी has an appointment on 2034-03-14 at 09:15.", "personal", "reminder"),
    ("पिछले client की filing date: 2032-05-12.", "legal", "filing-status"),
])
def test_person_or_matter_binding_must_survive_code_switching(text, domain, task):
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(text, domain, task)
