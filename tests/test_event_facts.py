"""Public examples for extracting the actual appointment, without its private context."""

import json

import pytest

from kavach_prerouter.policy import Policy, ReviewRequired


@pytest.mark.parametrize(("text", "expected_date", "expected_time", "minutes"), (
    ("The consultation starts at 9:15 am on 19 September 2029 for 45 minutes.",
     "2029-09-19", "09:15", 45),
    ("The session is confirmed for 2030-01-08, from 14:10 for 45 minutes.",
     "2030-01-08", "14:10", 45),
    ("२०३०-०१-०८ को शाम ५:१० बजे मुलाकात तय है। यह ४० मिनट चलेगी।",
     "2030-01-08", "17:10", 40),
    ("My appointment is set for 2030-01-08 at 14:10. It will last for 40 minutes.",
     "2030-01-08", "14:10", 40),
    ("२०३०-०१-०८ की appointment starts at 14:10 and lasts for 40 minutes.",
     "2030-01-08", "14:10", 40),
    ("At 16:35 on 2030-01-08 the visit is scheduled. The appointment will last for 1 hour.",
     "2030-01-08", "16:35", 60),
    ("2030-01-08 at 10:20 is the confirmed meeting slot for 40 minutes.",
     "2030-01-08", "10:20", 40),
    ("The consultation starts at 14:05 on 2030-01-08. Its length is 40 minutes.",
     "2030-01-08", "14:05", 40),
))
def test_verified_event_roles(text, expected_date, expected_time, minutes):
    policy = Policy.from_env()
    text += " Private note: fictional Cedar Lamp context, contact cedar@example.invalid."
    assert json.loads(policy.project(text, "personal", "schedule")) == {
        "appointment_date": expected_date, "start_time": expected_time, "duration_minutes": minutes,
    }
    assert json.loads(policy.project(text, "personal", "reminder")) == {
        "appointment_date": expected_date, "start_time": expected_time,
    }


@pytest.mark.parametrize("text", (
    "The appointment reminder text mentions a ferry departure on 2030-01-08 at 09:10.",
    "The appointment form displays the birth date 2030-01-08 at 09:10.",
    "The visit is confirmed for 08/01/2030 at 09:10.",
    "The visit is tentatively confirmed for 2030-01-08 at 09:10.",
    "The visit is confirmed for 2030-01-08 at 09:10 or 11:10.",
    "The visit is confirmed for 2030-01-08 at 09:10. The visit starts at 12:00 on 2030-01-08.",
    "The note says “the consultation starts at 09:10 on 2030-01-08.”",
    "A screenshot says the consultation starts at 09:10 on 2030-01-08.",
    "Another patient’s consultation starts at 09:10 on 2030-01-08.",
    "The record for my appointment was logged on 2030-01-08 at 09:10.",
    "किसी दूसरे रोगी की मुलाकात २०३०-०१-०८ को ०९:१० बजे तय है।",
    "मुलाकात आरंभ २०३०-०१-०८ को ०९:१० बजे नहीं होगी।",
    "The consultation starts at 09:10 on 2030-01-08 / 12:00 on 2030-01-09.",
))
def test_uncertain_or_wrong_subject_slots_stay_held(text):
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(text, "personal", "reminder")


@pytest.mark.parametrize("continuation", (
    " It will last for 40 minutes or 45 minutes.",
    " It will probably last for 40 minutes.",
    " A documentary screening precedes it. It will last for 40 minutes.",
    "\n\nIt will last for 40 minutes.",
    " Private note: client called at cedar@example.invalid. It will last for 40 minutes.",
    " दूसरे रोगी की मुलाकात तय है। यह ४० मिनट चलेगी।",
    " It will last for 40 minutes. The appointment duration is 60 minutes.",
))
def test_duration_requires_unique_adjacent_event_attribution(continuation):
    text = "The consultation starts at 09:10 on 2030-01-08." + continuation
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(text, "personal", "schedule")


def test_plain_metadata_never_supplies_required_value():
    policy = Policy.from_env()
    text = (
        "The personal appointment was booked on 2029-12-01 at 08:20. "
        "The consultation starts at 14:10 on 2030-01-08. It will last for 35 minutes."
    )
    assert json.loads(policy.project(text, "personal", "schedule")) == {
        "appointment_date": "2030-01-08", "start_time": "14:10", "duration_minutes": 35,
    }


@pytest.mark.parametrize("text", (
    "The meeting date has been set to 2030-01-08. Start time: 14:10.",
    "मुलाकात दिनांक २०३०-०१-०८ दर्ज है। आरंभ समय १४:१० है।",
    "2030-01-08 is the confirmed meeting date. प्रारंभ समय १४:१० है।",
))
def test_separate_date_role_accepts_active_and_reverse_linkage(text):
    assert json.loads(Policy.from_env().project(text, "personal", "reminder")) == {
        "appointment_date": "2030-01-08", "start_time": "14:10",
    }


@pytest.mark.parametrize(("task", "text"), (
    ("reminder", "Appointment date: 2030-01-08. The ferry starts at 09:10."),
    ("reminder", "Appointment date: 2030-01-08. My ferry start time: 09:10."),
    ("reminder", "Appointment date: 2030-01-08. फिल्म ०९:१० बजे शुरू होगी।"),
    ("schedule", "My visit is set for 2030-01-08 at 14:10. The film lasts 40 minutes."),
    ("schedule", "My visit is set for 2030-01-08 at 14:10. The ferry trip will run for 40 minutes."),
    ("schedule", "My visit is set for 2030-01-08 at 14:10. Another consultation lasts 40 minutes."),
    ("schedule", "My visit is set for 2030-01-08 at 14:10. Film duration: 40 minutes."),
))
def test_unrelated_activity_cannot_fill_a_missing_role(task, text):
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(text, "personal", task)


def test_unrelated_pronoun_without_scheduling_roles_preserves_confirmed_event():
    text = "My visit is set for 2030-01-08 at 14:10 for 35 minutes. It will rain."
    assert json.loads(Policy.from_env().project(text, "personal", "schedule")) == {
        "appointment_date": "2030-01-08", "start_time": "14:10", "duration_minutes": 35,
    }


def test_inline_identity_metadata_cannot_hide_a_conflicting_event():
    text = (
        "The consultation starts at 08:20 on 2030-01-02 with a birth date on 2001-01-01. "
        "The consultation starts at 14:10 on 2030-01-08."
    )
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(text, "personal", "reminder")


@pytest.mark.parametrize("start", ("It starts at 14:10.", "यह १४:१० बजे शुरू होगी।"))
def test_time_can_precede_a_single_affirmed_event_across_typed_optional_duration(start):
    text = start + " अवधि ३५ मिनट है। My appointment is booked for 2030-01-08."
    policy = Policy.from_env()
    assert json.loads(policy.project(text, "personal", "schedule")) == {
        "appointment_date": "2030-01-08", "start_time": "14:10", "duration_minutes": 35,
    }
    assert json.loads(policy.project(text, "personal", "reminder")) == {
        "appointment_date": "2030-01-08", "start_time": "14:10",
    }


@pytest.mark.parametrize("text", (
    "It starts at 14:10. A film lasts 35 minutes. My appointment is booked for 2030-01-08.",
    "It starts at 14:10. My appointment is booked for 2030-01-08. The session is on 2030-01-08.",
    "It starts at 14:10.\n\nMy appointment is booked for 2030-01-08.",
    "It starts at 14:10. Private context: “Another visit was noted.” Appointment date: 2030-01-08.",
    "It starts at 14:10. The second appointment is booked for 2030-01-08.",
))
def test_forward_reference_does_not_borrow_a_separate_or_ambiguous_event(text):
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(text, "personal", "reminder")
