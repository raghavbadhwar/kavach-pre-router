"""Independent examples of affirmative scheduling roles and document authority."""

import json

import httpx
import pytest

from evaluation.qualification.qualified_gateway import qualified_gateway
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.policy import Policy, ReviewRequired


DATE = "2032-04-19"
CLOCK = "07:20"
MINUTES = 45


AFFIRMED_SOURCES = (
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
    "The assigned start time is 07:20. The confirmed consultation date is 19 April 2032. "
    "The scheduled session takes 45 minutes.",
    "भेंट की निर्धारित तिथि १९ अप्रैल २०३२ है। बैठक शुरू होगी ०७:२० बजे। अवधि ४५ मिनट।",
    "कार्यक्रम शुरू होगा ०७:२० बजे। नियुक्ति की पुष्ट तारीख २०३२-०४-१९ दर्ज है। अवधि: ४५ मिनट।",
    "# Confirmed visit\n- **Appointment date:** 2032-04-19\n"
    "- **Start time**: 07:20\n- **Duration minutes:** 45",
    "| Field | Value |\n| --- | --- |\n| मुलाकात की तिथि | २०३२-०४-१९ |\n"
    "| प्रारंभ समय | ०७:२० |\n| अवधि | ४५ मिनट |",
    "Appointment date:\n2032-04-19\nStart time:\n07:20\nDuration:\n45 minutes",
    "Appointment date: 2032-04-19. The visit in the issued notice commences at 07:20. "
    "The agreed session occupies a 45 minute slot on the timetable.",
    "भेंट की तिथि २०३२-०४-१९ है। इस सत्र की हस्ताक्षरित पर्ची के अनुसार "
    "अंदर बुलाकर वार्ता ०७:२० बजे आरंभ करेंगे। इस सत्र के लिए कार्यक्रम में ४५ मिनट खाली रखे गए हैं।",
    "Appointment date: 2032-04-19. Booking final है और confirmed visit ०७:२० बजे शुरू होगी। "
    "इस scheduled consultation के लिए agenda में पूरा 45 minutes का slot आरक्षित है।",
)
PRIVATE = "Private note: Cedar clinic billing context, mark cedar.private@example.invalid."


@pytest.mark.parametrize("source", AFFIRMED_SOURCES)
def test_paired_task_grounding_in_affirmed_document_prose(source):
    policy = Policy.from_env()
    assert json.loads(policy.project(source + "\n" + PRIVATE, "personal", "schedule")) == {
        "appointment_date": DATE, "start_time": CLOCK, "duration_minutes": MINUTES,
    }
    assert json.loads(policy.project(source + "\n" + PRIVATE, "personal", "reminder")) == {
        "appointment_date": DATE, "start_time": CLOCK,
    }


HELD_SOURCES = (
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
    "The scheduled ferry start time is 07:20. The confirmed consultation date is 19 April 2032.",
    "| Appointment date | 08/09/2032 |\n| Start time | 07:20 |",
    "Copied record:\n- **Appointment date:** 2032-04-19\n- **Start time:** 07:20",
    "Appointment date:\n\n2032-04-19\nStart time:\n07:20",
    "| Appointment date | 2032-04-19 |\n| Start time | 07:20 |\n| Start time | 09:10 |",
    "| Appointment date | 2032-04-19 |\n| Start time | 07:20 |\n| Start time | “09:10” |",
    "| Appointment date | 2032-04-19 |\n| Start time | 07:20 |\n| Start time | 10ish |",
    "- **Appointment date:** 2032-04-19\n- **Start time:** 07:20\n- **Start time:** unconfirmed",
    "Appointment date: 2032-04-19. Booking final है और तय visit 07:20 पर check-in पूरा होते ही शुरू होगी।",
    "Appointment date: 2032-04-19. The visit on the accepted booking would commence at 07:20 if cleared.",
    "Confirmed agenda: A visitor merely says the appointment begins on 2032-04-19 at 07:20.",
    "Confirmed agenda: A greeting. A copied recorder note: the appointment begins on 2032-04-19 at 07:20.",
)


@pytest.mark.parametrize("source", HELD_SOURCES)
def test_qualified_document_wrapper_cannot_authorize_uncertain_or_non_event_data(source):
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(source, "personal", "reminder")


def test_personal_provenance_only_exports_requested_fields_and_holds_before_provider(tmp_path):
    with fixture_provider() as local, fixture_provider() as external, qualified_gateway(
        tmp_path, local, external,
    ) as (origin, issue, _), httpx.Client(base_url=origin, trust_env=False, timeout=10) as api:
        def send(task, source):
            token = issue("personal", task, "personal-test-operator", {"submit"})
            return api.post("/v1/chat/completions", headers={"Authorization": "Bearer " + token}, json={
                "model": "kavach-echo", "messages": [{"role": "user", "content": source}],
            })

        for source in AFFIRMED_SOURCES:
            for task in ("schedule", "reminder"):
                result = send(task, source + "\n" + PRIVATE)
                assert result.status_code == 200, (source, result.json())
                attempt = local.requests[-1]["body"]
                expected = {"appointment_date": DATE, "start_time": CLOCK}
                if task == "schedule":
                    expected["duration_minutes"] = MINUTES
                messages = json.loads(attempt)["messages"]
                assert [m["role"] for m in messages] == ["system", "user"]
                assert json.loads(messages[-1]["content"]) == expected
                assert b"Cedar clinic" not in attempt and b"cedar.private@example.invalid" not in attempt
        assert len(local.requests) == len(AFFIRMED_SOURCES) * 2

        for source in HELD_SOURCES:
            held = send("reminder", source)
            assert held.status_code == 202 and held.json()["state"] == "held"
        assert len(local.requests) == len(AFFIRMED_SOURCES) * 2
        assert external.requests == []
