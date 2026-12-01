"""Typed appointment facts require affirmative event roles and local evidence."""

import json

import httpx
import pytest

from evaluation.qualification.qualified_gateway import qualified_gateway
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.policy import Policy, ReviewRequired


DAY, CLOCK, LENGTH = "2041-03-19", "14:20", 45
RECORD_FIELDS = "Appointment date: 2041-03-19. Start time: 14:20."
CURRENT = "The coordinator marked this booking as confirmed."
POSITIVES = (
    "On 19 March 2041, the consultation begins at 14:20. The consultation lasts 45 minutes.",
    "१९ मार्च २०४१ को यह सत्र १४:२० बजे आरंभ होगा। सत्र ४५ मिनट चलेगा।",
    "2041-03-19 को मेरी appointment 14:20 बजे शुरू है। अवधि 45 minutes है।",
    "परामर्श date: 2041-03-19। आरंभ time: 14:20। अवधि: 45 मिनट।",
    "Appointment तिथि: 2041-03-19। Start समय: 14:20। अवधि: 45 मिनट।",
    f"{CURRENT} Reserve 45 minutes for the consultation. {RECORD_FIELDS}",
    f"The record owner's age is 68 years. {RECORD_FIELDS} Duration: 45 minutes.",
)


def expected(task):
    fields = {"appointment_date": DAY, "start_time": CLOCK}
    if task == "schedule":
        fields["duration_minutes"] = LENGTH
    return fields


@pytest.mark.parametrize("source", POSITIVES)
def test_natural_and_bilingual_records_disclose_only_requested_fields(source):
    policy = Policy.from_env()
    for task in ("schedule", "reminder"):
        assert json.loads(policy.project(source, "personal", task)) == expected(task)


HELD = (
    ("schedule", f"Reserve 45 minutes for the consultation. {RECORD_FIELDS}"),
    ("schedule", f"{CURRENT}\n\nReserve 45 minutes for the consultation. {RECORD_FIELDS}"),
    ("schedule", f"{CURRENT} Reserve 45 minutes for the consultation.\n\n{RECORD_FIELDS}"),
    ("schedule", f"{CURRENT} Reserve 45 or 60 minutes for the consultation. {RECORD_FIELDS}"),
    ("schedule", f"{CURRENT} Reserve 45 minutes for another consultation. {RECORD_FIELDS}"),
    ("schedule", f"{CURRENT} Reserve 45 minutes for the consultation. {RECORD_FIELDS} Duration: 65 minutes."),
    ("reminder", "On 19 March 2041, the ferry starts at 14:20."),
    ("reminder", "On 19 March 2041, the consultation begins at 14:20 or 15:20."),
    ("reminder", "On 03/04/2041, the appointment begins at 14:20."),
    ("reminder", "2041-03-19 को किसी दूसरे की appointment 14:20 बजे शुरू है।"),
    ("reminder", "2041-03-19 को मेरी appointment 14:20 बजे शुरू नहीं है।"),
    ("reminder", "Appointment तिथि: 2041-03-19। Ferry start समय: 14:20।"),
    ("reminder", "The record owner's age is 68 years, and the subject could be another appointment."),
)


@pytest.mark.parametrize(("task", "source"), HELD)
def test_ambiguous_authority_subject_times_and_allocations_stay_held(task, source):
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(source, "personal", task)


def test_personal_record_projection_uses_public_gateway_and_actual_provider_bytes(tmp_path):
    with fixture_provider() as upstream, fixture_provider() as external, qualified_gateway(
        tmp_path, upstream, external,
    ) as (origin, issue, _), httpx.Client(base_url=origin, trust_env=False, timeout=10) as client:
        def submit(source, task):
            token = issue("personal", task, "fixture-personal", {"submit"})
            return client.post("/v1/chat/completions", headers={"Authorization": "Bearer " + token}, json={
                "model": "kavach-echo", "messages": [{"role": "user", "content": source}],
            })

        for source in POSITIVES:
            for task in ("schedule", "reminder"):
                response = submit(source + "\nPrivate note: fictional Hushed Fern, fern@example.invalid.", task)
                assert response.status_code == 200
                raw = upstream.requests[-1]["body"]
                assert json.loads(json.loads(raw)["messages"][-1]["content"]) == expected(task)
                assert b"Hushed Fern" not in raw and b"fern@example.invalid" not in raw
        for task, source in HELD:
            assert submit(source, task).status_code == 202
        assert len(upstream.requests) == 2 * len(POSITIVES)
        assert external.requests == []
