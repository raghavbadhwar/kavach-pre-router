"""Exercise cross-language event relations without moving unrelated facts into a slot."""

import json

import httpx
import pytest

from evaluation.qualification.qualified_gateway import qualified_gateway
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.policy import Policy, ReviewRequired


DAY, CLOCK, MINUTES = "2042-06-15", "16:20", 85
EVENT = "The appointment starts at 16:20 on 2042-06-15."
SOURCES = (
    "2042-06-15 को हमारी meeting starts at 16:20। यह 1 घंटा और 25 minutes चलेगी।",
    "The consultation होगी on 2042-06-15 at 16:20. मुलाकात takes 1 hour 25 मिनट।",
    "On 15 June 2042, यह सत्र at 16:20 begins. इस सत्र की अवधि 85 मिनट है।",
    "At 16:20, the appointment on 2042-06-15 begins. The appointment lasts 1 hour and 25 minutes.",
    "मुलाकात 2042-06-15 को 16:20 बजे begins. मुलाकात 1 hour 25 मिनट चलेगी।",
    "सत्र begins on 2042-06-15 at 16:20. सत्र के लिए 1 घंटा और 25 minutes तय है।",
    "परामर्श 16:20 बजे commence होगा। Consultation 2042-06-15 को तय है। इस परामर्श की अवधि 85 मिनट है।",
    "The visit from 16:20 begin होगी। यह भेंट on 15 June 2042 is confirmed. The visit will last 85 minutes.",
    "मुलाकात 4:20 pm पर start होगी। The visit 2042-06-15 को है। Duration: 85 minutes.",
)


def expected(task):
    fields = {"appointment_date": DAY, "start_time": CLOCK}
    if task == "schedule":
        fields["duration_minutes"] = MINUTES
    return fields


@pytest.mark.parametrize("source", SOURCES)
def test_code_switched_relations_keep_the_same_typed_claims(source):
    policy = Policy.from_env()
    for task in ("schedule", "reminder"):
        assert json.loads(policy.project(source, "personal", task)) == expected(task)


HELD = (
    ("reminder", "At 16:20, the ferry on 2042-06-15 begins."),
    ("reminder", "The consultation might be on 2042-06-15 at 16:20."),
    ("reminder", "2042-06-15 को दूसरी meeting starts at 16:20।"),
    ("reminder", "The consultation होगी on 2042-06-15 at 16:20 or 17:20."),
    ("reminder", "At 16:20, this copied entry states the appointment on 2042-06-15 begins."),
    ("reminder", "The consultation 16:20 बजे समाप्त होगी। The appointment 2042-06-15 को है।"),
    ("reminder", "The appointment 2042-06-15 को confirm होना बाकी है। The consultation 16:20 बजे start होगी।"),
    ("reminder", "Flight 16:20 बजे commence होगी। The consultation 2042-06-15 को है।"),
    ("schedule", EVENT + " It lasts 1 hour and 60 minutes."),
    ("schedule", EVENT + " It lasts 1 minute and 25 minutes."),
    ("schedule", EVENT + " It lasts 1 hour or 25 minutes."),
    ("schedule", EVENT + " The walk takes 1 hour and 25 minutes."),
    ("schedule", EVENT + "\n\nIt lasts 1 hour and 25 minutes."),
)


@pytest.mark.parametrize(("task", "source"), HELD)
def test_mixed_claims_with_ambiguous_role_or_units_stay_held(task, source):
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(source, "personal", task)


def test_closed_mixed_fields_on_real_http_and_no_provider_attempt_for_holds(tmp_path):
    with fixture_provider() as provider, fixture_provider() as external, qualified_gateway(
        tmp_path, provider, external,
    ) as (origin, issue, _), httpx.Client(base_url=origin, trust_env=False, timeout=10) as client:
        tokens = {task: {"Authorization": "Bearer " + issue("personal", task, "public-mixed", {"submit"})}
                  for task in ("schedule", "reminder")}

        def post(task, source):
            return client.post("/v1/chat/completions", headers=tokens[task], json={
                "model": "kavach-echo", "messages": [{"role": "user", "content": source}],
            })

        for source in SOURCES:
            for task in ("schedule", "reminder"):
                result = post(task, source + "\nPrivate note: rehearsal materials for inkwell@example.invalid.")
                assert result.status_code == 200
                raw = provider.requests[-1]["body"]
                assert json.loads(json.loads(raw)["messages"][-1]["content"]) == expected(task)
                assert b"inkwell@example.invalid" not in raw
        for task, source in HELD:
            assert post(task, source).status_code == 202
        assert len(provider.requests) == len(SOURCES) * 2
        assert external.requests == []
