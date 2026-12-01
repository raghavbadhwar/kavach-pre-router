"""Fixed synthetic banking, legal and personal inputs for the socket soak."""

import hashlib
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from evaluation.synthetic_provider import json_bytes

CLIENTS = 16
REQUEST_BYTES = 4096
MODEL = "kavach-echo"
MODEL_PATH = "/v1/chat/completions"
DOMAINS = ("banking", "legal", "personal")
TASKS = {"banking": "affordability", "legal": "deadline", "personal": "schedule"}
STRUCTURAL = "structural"
HIGH_ASSURANCE = "high-assurance"


@dataclass(frozen=True, slots=True)
class Case:
    client: int
    tenant: str
    matter: str
    session: str
    domain: str
    task: str
    source: str
    contact: str
    private_label: str
    facts: dict
    body: bytes

    def expected(self, profile):
        return self.source if profile == STRUCTURAL else json_bytes(answer(self.facts)).decode()


def answer(facts):
    if set(facts) == {"currency", "monthly_income", "existing_payment", "proposed_payment"}:
        total = facts["existing_payment"] + facts["proposed_payment"]
        return {"currency": facts["currency"], "total_payment": total,
                "remaining_income": facts["monthly_income"] - total}
    if set(facts) == {"filing_date", "deadline_date"}:
        days = (date.fromisoformat(facts["deadline_date"]) - date.fromisoformat(facts["filing_date"])).days
        return {"days_until_deadline": days}
    if set(facts) == {"appointment_date", "start_time", "duration_minutes"}:
        start = datetime.combine(date.fromisoformat(facts["appointment_date"]), time.fromisoformat(facts["start_time"]))
        finish = start + timedelta(minutes=facts["duration_minutes"])
        return {"appointment_date": facts["appointment_date"], "end_time": finish.strftime("%H:%M")}
    raise ValueError("Unexpected fixture task facts.")


def body_for(source):
    return json_bytes({"model": MODEL, "messages": [{"role": "user", "content": source}]})


def source_and_facts(domain, index):
    if domain == "banking":
        income, existing, proposed = 55000 + 1000 * index, 3000 + 100 * index, 6500 + 150 * index
        return (
            f"Net monthly income is INR {income}. Existing monthly payments total INR {existing}; "
            f"the proposed installment is {proposed} rupees.",
            {"currency": "INR", "monthly_income": income, "existing_payment": existing, "proposed_payment": proposed},
        )
    if domain == "legal":
        filing, deadline = f"2026-11-{4 + index:02d}", f"2026-12-{8 + 2 * (index % 10):02d}"
        return (f"Filing date: {filing}. Deadline date: {deadline}.",
                {"filing_date": filing, "deadline_date": deadline})
    appointment, starts, duration = f"2026-11-{4 + index:02d}", f"{8 + index % 9:02d}:{index:02d}", 25 + index
    return (f"Appointment date: {appointment}; Start time: {starts}; Duration minutes: {duration}.",
            {"appointment_date": appointment, "start_time": starts, "duration_minutes": duration})


def cases_for_clients():
    padding = {
        "banking": " internal reconciliation narrative and settlement annotations prepared for authorized reviewers",
        "legal": " privileged preparation narrative and internal document sequence annotations for the authorized team",
        "personal": " private household planning notes and attendance arrangements for authorized review",
    }
    result = []
    for index in range(CLIENTS):
        client_cases = []
        for domain in DOMAINS:
            prefix, facts = source_and_facts(domain, index)
            contact = f"{domain}.load.client{index:02d}@example.invalid"
            label = f"Fictional Private Packet {chr(ord('A') + index)}"
            source = f"{prefix}\nContact email: {contact}\nPrivate note: {label} and {padding[domain].strip()}"
            remaining = REQUEST_BYTES - len(body_for(source))
            suffix = (padding[domain] * (remaining // len(padding[domain]) + 1))[:remaining]
            source += suffix
            body = body_for(source)
            if len(body) != REQUEST_BYTES:
                raise AssertionError("The serialized request must be exactly 4096 bytes.")
            client_cases.append(Case(index, f"fixture-tenant-{index // 4}", f"fixture-matter-{index % 4}",
                                     "reused-session-label", domain, TASKS[domain], source, contact, label, facts, body))
        result.append(tuple(client_cases))
    return tuple(result)


def workload_hash(clients):
    digest = hashlib.sha256()
    for cases in clients:
        for case in cases:
            digest.update(case.body)
    return digest.hexdigest()
