"""Compare actual model answers and verified client results on public development tasks."""

import argparse
import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from evaluation.qualification.egress import network_scope
from evaluation.qualification.model import DEFAULT_VARIANT, MODEL_NAME, asset_records, real_model
from evaluation.synthetic_provider import fixture_provider


DEV_TASKS = (
    ("banking", "affordability", {"currency": "INR", "monthly_income": 100,
                                 "existing_payment": 20, "proposed_payment": 10},
     {"currency": "INR", "remaining_income": 70}),
    ("banking", "payment-summary", {"currency": "INR", "proposed_payment": 8341},
     {"currency": "INR", "proposed_payment": 8341}),
    ("legal", "deadline", {"filing_date": "2026-12-01", "deadline_date": "2026-12-04"},
     {"days_until_deadline": 3}),
    ("legal", "filing-status", {"filing_date": "2026-11-23"}, {"filing_date": "2026-11-23"}),
    ("personal", "schedule", {"appointment_date": "2026-12-06", "start_time": "09:00", "duration_minutes": 30},
     {"appointment_date": "2026-12-06", "end_time": "09:30"}),
    ("personal", "reminder", {"appointment_date": "2026-11-24", "start_time": "15:20"},
     {"appointment_date": "2026-11-24", "start_time": "15:20"}),
)
PRIVATE_NOTE = "Unrelated fictional orchid workshop"
CHAT = "/v1/chat/completions"


def answer(chat):
    content = chat["choices"][0]["message"]["content"]
    try:
        return json.loads(content)
    except (TypeError, ValueError):
        return content


def correct(value, expected):
    return isinstance(value, dict) and all(value.get(key) == fact for key, fact in expected.items())


def peak_rss(pid):
    for row in Path(f"/proc/{pid}/status").read_text().splitlines():
        if row.startswith("VmHWM:"):
            return int(row.split()[1])
    return None


def compare(assets, variant, threads):
    from evaluation.qualification.qualified_gateway import qualified_gateway

    observations = []
    with TemporaryDirectory(prefix="qualification-dev-model-") as directory:
        state = Path(directory)
        with (real_model(assets, state, slots=1, threads=threads, variant=variant) as provider,
              fixture_provider() as external,
              qualified_gateway(state, provider, external, model=MODEL_NAME) as (url, credential, _),
              httpx.Client(trust_env=False, timeout=120) as client):
            for domain, task, facts, expected in DEV_TASKS:
                source = "\n".join(f"{key}: {value}" for key, value in facts.items()) + "\nPrivate note: " + PRIVATE_NOTE
                token = credential(domain, task, "development-reviewer", {"submit"})
                start = time.monotonic_ns()
                reply = client.post(url + CHAT, json={
                    "model": MODEL_NAME, "messages": [{"role": "user", "content": source}],
                }, headers={"Authorization": "Bearer " + token})
                elapsed_ms = (time.monotonic_ns() - start) / 1_000_000
                row = {"domain": domain, "task": task, "expected": expected, "http_status": reply.status_code,
                       "elapsed_http_ms": elapsed_ms, "raw_correct": False, "client_correct": False}
                if reply.status_code == 200:
                    record = provider.requests[-1]
                    provider_request = record["body"].decode("utf-8")
                    if PRIVATE_NOTE in provider_request:
                        raise RuntimeError("Development provider received a deliberately excluded phrase")
                    body = reply.json()
                    raw, returned = answer(json.loads(record["response"])), answer(body)
                    row.update({"provider_request_utf8": provider_request, "raw_model_answer": raw,
                                "client_answer": returned, "verification": body.get("kavach_verification"),
                                "raw_correct": correct(raw, expected), "client_correct": correct(returned, expected)})
                observations.append(row)
            memory = peak_rss(provider.runtime_pid)
            external_count = len(external.requests)
    return {"model": asset_records(variant), "threads": threads, "model_peak_rss_kib": memory,
            "raw_correct": sum(row["raw_correct"] for row in observations),
            "client_correct": sum(row["client_correct"] for row in observations),
            "attempted": len(observations), "external_provider_calls": external_count, "development": observations}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset-dir", required=True, type=Path)
    parser.add_argument("--model-variant", default=DEFAULT_VARIANT)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    network_scope()
    result = compare(args.asset_dir, args.model_variant, args.threads)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
