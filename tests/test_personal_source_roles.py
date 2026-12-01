"""Independent examples of affirmative scheduling roles and document authority."""

import json

import pytest

from kavach_prerouter.policy import Policy, ReviewRequired


DATE = "2032-04-19"
CLOCK = "07:20"
MINUTES = 45


@pytest.mark.parametrize("source", (
    "According to the signed booking, my consultation with Nova starts at 07:20 on 19 April 2032. "
    "The appointment will take 45 minutes.",
    "The verified calendar lists the visit on 2032-04-19 at 07:20. "
    "For this visit, 45 minutes have been allocated.",
    "Confirmed agenda: The appointment with Riley begins on 2032-04-19 at 07:20, at Oak Row Clinic. "
    "The duration of this appointment is 45 minutes.",
    "Per the approved appointment record, the visit is scheduled on 2032-04-19 at 07:20 local time. "
    "45 minutes are reserved for the visit.",
    "The appointment begins at 07:20 on 2032-04-19 for a duration of 45 minutes.",
    "The verified booking records the start of the appointment at 07:20. "
    "The date of the appointment is 2032-04-19. Its duration is 45 minutes.",
    "The approved schedule confirms the visit for 2032-04-19T07:20. "
    "The session lasts 45 minutes.",
    "The current reservation sets the appointment for 2032-04-19 at 07:20 with a 45-minute duration.",
    "अंतिम समय-सारणी के अनुसार मुलाकात 19 अप्रैल 2032 को ०७:२० बजे शुरू होगी। "
    "इस मुलाकात के लिए ४५ मिनट निश्चित हैं।",
    "सत्यापित कार्यक्रम में २०३२-०४-१९ को ०७:२० बजे बैठक तय है। "
    "बैठक के लिए ४५ मिनट आरक्षित हैं।",
    "The final timetable confirms मुलाकात २०३२-०४-१९ को ०७:२० बजे तय है। "
    "इस मुलाकात की अवधि ४५ मिनट है।",
    "इस अपॉइंटमेंट की शुरुआत ०७:२० बजे है। "
    "इस अपॉइंटमेंट का दिनांक २०३२-०४-१९ है। "
    "अवधि ४५ मिनट है।",
))
def test_paired_task_grounding_in_affirmed_document_prose(source):
    private = "Private note: Cedar clinic billing context, mark cedar.private@example.invalid."
    policy = Policy.from_env()
    assert json.loads(policy.project(source + "\n" + private, "personal", "schedule")) == {
        "appointment_date": DATE, "start_time": CLOCK, "duration_minutes": MINUTES,
    }
    assert json.loads(policy.project(source + "\n" + private, "personal", "reminder")) == {
        "appointment_date": DATE, "start_time": CLOCK,
    }


@pytest.mark.parametrize("source", (
    "According to an unsigned booking, my consultation starts at 07:20 on 2032-04-19.",
    "The verified calendar records a birth date as 2032-04-19 at 07:20.",
    "The final appointment record lists the reminder's creation timestamp as 2032-04-19 at 07:20.",
    "The verified booking records the other patient's appointment at 07:20 on 2032-04-19.",
    "Verified appointment record: The appointment could begin at 07:20 on 19 April 2032.",
    "The approved booking records the appointment is scheduled for 09/10/2032 at 07:20.",
    "The verified booking lists the appointment at 07:20 on 2032-04-19 or 08:20 on 2032-04-19.",
    "The verified booking lists the consultation at 07:20 on 2032-04-19T08:20.",
    "The verified booking lists the appointment at 07:20 on 2032-04-19, at West Clinic Room 4 at 08:20.",
    "The approved booking confirms “The appointment begins at 07:20 on 19 April 2032.”",
    "सत्यापित कार्यक्रम में दूसरे रोगी की मुलाकात २०३२-०४-१९ को ०७:२० बजे तय है।",
))
def test_qualified_document_wrapper_cannot_authorize_uncertain_or_non_event_data(source):
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(source, "personal", "reminder")
