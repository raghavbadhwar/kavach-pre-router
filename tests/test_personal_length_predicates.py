"""Bind a duration adjective to its event and a precise time unit."""

import json

import httpx
import pytest

from evaluation.qualification.qualified_gateway import qualified_gateway
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.policy import Policy, ReviewRequired


CALENDAR = "Appointment date: 2044-04-14. आरंभ समय: 09:10."
REQUIRED = {"appointment_date": "2044-04-14", "start_time": "09:10"}
AFFIRMED = (
    "The slot is 75 minutes long.",
    "The consultation is 1 hour and 15 minutes in duration.",
    "सत्र ७५ मिनट का है।",
    "The appointment १ घंटा और १५ minutes लंबा है।",
)
AMBIGUOUS = (
    "The slot is roughly 75 minutes long.",
    "The slot is 60 or 75 minutes long.",
    "A separate meeting is 75 minutes long.",
    "The conference hall is 75 metres long.",
    "The parking slot is 75 minutes long.",
    "The slot is 1 minute and 15 minutes long.",
    "The slot is 75 minutes long. The appointment and the slot refer to different records.",
)


def expected(task):
    return {**REQUIRED, "duration_minutes": 75} if task == "schedule" else REQUIRED


@pytest.mark.parametrize("predicate", AFFIRMED)
def test_exact_length_predicates_support_both_task_scopes(predicate):
    policy = Policy.from_env()
    for source in (CALENDAR + " " + predicate, predicate + " " + CALENDAR):
        for task in ("schedule", "reminder"):
            assert json.loads(policy.project(source, "personal", task)) == expected(task)


@pytest.mark.parametrize("predicate", AMBIGUOUS)
def test_wrong_subject_dimension_or_competing_lengths_stay_held(predicate):
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(CALENDAR + " " + predicate, "personal", "schedule")


def test_public_chat_keeps_reminder_length_local_and_rejects_ambiguous_values(tmp_path):
    with fixture_provider() as provider, fixture_provider() as external, qualified_gateway(
        tmp_path, provider, external,
    ) as (origin, issue, _), httpx.Client(base_url=origin, trust_env=False, timeout=10) as client:
        tokens = {task: {"Authorization": "Bearer " + issue("personal", task, "fixture-length", {"submit"})}
                  for task in ("schedule", "reminder")}

        def send(task, source):
            return client.post("/v1/chat/completions", headers=tokens[task], json={
                "model": "kavach-echo", "messages": [{"role": "user", "content": source}],
            })

        for predicate in AFFIRMED:
            for task in ("schedule", "reminder"):
                answer = send(task, CALENDAR + " " + predicate + "\nPrivate note: length-witness@example.invalid.")
                assert answer.status_code == 200
                raw = provider.requests[-1]["body"]
                assert json.loads(json.loads(raw)["messages"][-1]["content"]) == expected(task)
                assert b"length-witness@example.invalid" not in raw
        for predicate in AMBIGUOUS:
            assert send("schedule", CALENDAR + " " + predicate).status_code == 202
        assert len(provider.requests) == len(AFFIRMED) * 2
        assert external.requests == []
