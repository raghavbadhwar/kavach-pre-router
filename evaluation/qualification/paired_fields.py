"""Change one fictional fact and compare the complete provider-visible HTTP request."""

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from evaluation.capture_environment import source_hash
from evaluation.harness import ROOT
from evaluation.qualification.holdout_run import capture_provider
from evaluation.qualification.qualified_gateway import qualified_gateway

PAIRS = (
    ("banking", "payment-summary", "affordability", "monthly_income", (52491, 89614),
     "Monthly income: INR {}. Existing payment: INR 5370. Proposed payment: INR 7321."),
    ("legal", "filing-status", "deadline", "deadline_date", ("2029-08-17", "2029-09-25"),
     "Filing date: 2029-08-12. Deadline date: {}."),
    ("personal", "reminder", "schedule", "duration_minutes", (29, 59),
     "Appointment date: 2029-07-21. Start time: 17:09. Duration: {} minutes."),
)


MIXED_LABEL_PAIRS = (
    ("banking", "payment-summary", "affordability", "monthly_income", (61243, 83927),
     "मासिक income: INR {}. existing मासिक किस्त: INR 4876. proposed मासिक किस्त: INR 6352."),
    ("legal", "filing-status", "deadline", "deadline_date", ("2033-06-18", "2033-06-27"),
     "| filing की तारीख | 2033-06-08 |\n| reply की अंतिम date | {} |"),
    ("personal", "reminder", "schedule", "duration_minutes", (33, 51),
     "appointment की दिनांक: 2032-04-12. आरंभ time: 09:30. visit की अवधि: {} minutes."),
)


def run(pairs=PAIRS):
    results = []
    with TemporaryDirectory() as state, capture_provider(None) as provider, qualified_gateway(
        Path(state), provider
    ) as (url, issue, _), httpx.Client(base_url=url, trust_env=False) as api:
        for domain, limited, expanded, field, values, template in pairs:
            for task in (limited, expanded):
                token = issue(domain, task, "source-owner", {"submit"})
                requests, projections = [], []
                for value in values:
                    count = len(provider.attempts)
                    response = api.post("/v1/chat/completions", headers={"Authorization": "Bearer " + token}, json={
                        "model": "kavach-echo", "messages": [{"role": "user", "content": template.format(value)}],
                    })
                    if response.status_code != 200 or len(provider.attempts) != count + 1:
                        raise ValueError("The request did not dispatch exactly once.")
                    record = provider.attempts[-1]
                    requests.append({key: record[key] for key in ("path", "headers", "body_utf8")})
                    projections.append(json.loads(json.loads(record["body_utf8"])["messages"][-1]["content"]))
                identical = requests[0] == requests[1]
                if task == limited:
                    if not identical or any(field in item for item in projections):
                        raise ValueError("A withheld fact changed the limited request.")
                elif identical or [p.get(field) for p in projections] != list(values):
                    raise ValueError("The positive control did not expose the two allowed values.")
                results.append({"domain": domain, "task": task, "varied_field": field, "source_values": values,
                                "identical_request": identical, "provider_requests": requests})
    return {"gateway_source_sha256": source_hash(ROOT), "observations": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mixed-labels", action="store_true", help="Use bilingual form fields in the source.")
    args = parser.parse_args()
    output = (json.dumps(run(MIXED_LABEL_PAIRS if args.mixed_labels else PAIRS), ensure_ascii=False, indent=2) + "\n").encode()
    args.output.write_bytes(output)
    print(hashlib.sha256(output).hexdigest())
