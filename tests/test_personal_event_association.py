"""Keep personal calendar claims attached to one operative appointment."""

import json

import httpx
import pytest

from evaluation.qualification.qualified_gateway import qualified_gateway
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.policy import Policy, ReviewRequired


DATE, CLOCK = "2044-11-26", "09:10"
NAMED_START = f"The consultation with Mira begins at {CLOCK}."
GENERIC_DATE = f"The visit on {DATE} is confirmed."
TYPED = f"Appointment date: {DATE}. Start time: {CLOCK}."


HELD = (
    f"{NAMED_START} {GENERIC_DATE} These are two independent activities.",
    f"{NAMED_START} {GENERIC_DATE}",
    f"{NAMED_START} The appointment with Sen on {DATE} is confirmed.",
    f"{NAMED_START}\n\nThe appointment with Mira on {DATE} is confirmed.",
    f"The consultation begins at {CLOCK}.\n\n{GENERIC_DATE}",
    f"The consultation begins at {CLOCK}. {GENERIC_DATE} The consultation and visit are unrelated.",
    "मुलाकात ९:१० बजे start होगी। Appointment २०४४-११-२६ को तय है। ये दो अलग-अलग मुलाकातें हैं।",
    f"These lines concern distinct sessions. {TYPED}",
    f"{NAMED_START} {GENERIC_DATE} Both entries describe the same appointment. These are separate activities.",
    "मीरा के साथ परामर्श starts at 09:10। सिया के साथ भेंट 2044-11-26 को तय है।",
    "Confirmed agenda: मीरा के साथ परामर्श starts at 09:10। "
    "Verified schedule: सिया के साथ भेंट 2044-11-26 को तय है।",
    f"The consultation begins at {CLOCK}. {GENERIC_DATE} The consultation is distinct from the visit.",
    f"The consultation begins at {CLOCK}. {GENERIC_DATE} Both belong to different records.",
    f"The consultation begins at {CLOCK}. {GENERIC_DATE} The consultation and the visit belong to different records.",
    f"Mira's appointment begins at {CLOCK}. Sen's appointment date is {DATE}.",
    "मीरा की appointment begins at 09:10। सिया की appointment date is 2044-11-26।",
)


@pytest.mark.parametrize("source", HELD)
def test_competing_event_evidence_cannot_be_combined(source):
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(source, "personal", "reminder")


AFFIRMED = (
    f"{NAMED_START} {GENERIC_DATE} Both entries describe the same visit.",
    f"Both entries describe the same visit. {NAMED_START} {GENERIC_DATE}",
    f"{NAMED_START} The appointment with Mira on {DATE} is confirmed.",
    f"{TYPED} Private note: An old diary concerns separate events.",
    "मुलाकात ९:१० बजे start होगी। Appointment २०४४-११-२६ को तय है। दोनों प्रविष्टियाँ इसी भेंट के लिए हैं।",
    "मीरा के साथ परामर्श starts at 09:10। मीरा के साथ भेंट 2044-11-26 को तय है।",
    "Confirmed agenda: मीरा के साथ परामर्श starts at 09:10। "
    "Verified schedule: मीरा के साथ भेंट 2044-11-26 को तय है।",
    f"Appointment date: {DATE}.\n\nStart time: {CLOCK}.",
    f"The appointment date is {DATE}.\n\nThe session begins at {CLOCK}.",
    f"{TYPED} The appointment is separate from the paperwork.",
    f"Mira’s appointment begins at {CLOCK}. Mira’s appointment date is {DATE}.",
    "मीरा की appointment begins at 09:10। मीरा की appointment date is 2044-11-26।",
)


@pytest.mark.parametrize("source", AFFIRMED)
def test_same_appointment_facts_still_combine(source):
    assert json.loads(Policy.from_env().project(source, "personal", "reminder")) == {
        "appointment_date": DATE, "start_time": CLOCK,
    }


def test_public_gateway_holds_cross_event_claims_before_provider_dispatch(tmp_path):
    with fixture_provider() as provider, fixture_provider() as external, qualified_gateway(
        tmp_path, provider, external,
    ) as (origin, issue, _), httpx.Client(base_url=origin, trust_env=False, timeout=10) as client:
        headers = {"Authorization": "Bearer " + issue("personal", "reminder", "fixture-calendar", {"submit"})}
        for status, sources in ((202, HELD), (200, AFFIRMED)):
            for source in sources:
                response = client.post("/v1/chat/completions", headers=headers, json={
                    "model": "kavach-echo", "messages": [{"role": "user", "content": source}],
                })
                assert response.status_code == status
            assert len(provider.requests) == (0 if status == 202 else len(AFFIRMED))
        for request in provider.requests:
            payload = json.loads(request["body"])
            assert json.loads(payload["messages"][-1]["content"]) == {"appointment_date": DATE, "start_time": CLOCK}
        assert external.requests == []
