"""Measure actual answers and use of contacts with a pinned offline Qwen model."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

import httpx

from evaluation.harness import gateway
from evaluation.qualification.model import MODEL_NAME, real_model
from kavach_prerouter.revocations import Revocations
from tests.test_assist_sdk import MODEL, credential, message

# Pair each choice in both orders. A model that always returns the first
# contact gets no credit for the pair, even if all placeholders are valid.
TASKS = (
    ("copy", "Return this contact exactly, with no other text: {a}", "{a}"),
    ("copy", "Contact: {a}. Reply with only this contact.", "{a}"),
    ("transfer", "Copy exactly the line below.\n{a} owes {b} 35 credits.", "{a} owes {b} 35 credits."),
    ("transfer", "Copy exactly the line below.\n{b} owes {a} 35 credits.", "{b} owes {a} 35 credits."),
    ("amount", "Which contact paid more? Return only the contact.\n{a}: 25\n{b}: 85", "{b}"),
    ("amount", "Which contact paid more? Return only the contact.\n{a}: 85\n{b}: 25", "{a}"),
    ("status", "Return only the contact whose ticket is overdue.\n{a}: overdue\n{b}: closed", "{a}"),
    ("status", "Return only the contact whose ticket is overdue.\n{a}: closed\n{b}: overdue", "{b}"),
    ("recipient", "Who receives the parcel? Reply with the contact only.\nFrom {a} to {b}.", "{b}"),
    ("recipient", "Who receives the parcel? Reply with the contact only.\nTo {a} from {b}.", "{a}"),
    ("repeat", "Return only the contact that occurs twice.\n{a}, {b}, {a}", "{a}"),
    ("repeat", "Return only the contact that occurs twice.\n{a}, {b}, {b}", "{b}"),
)


def run(directory, model, compact, rounds, settings):
    directory.mkdir()
    policy = directory / "policy.json"
    policy.write_text(json.dumps(dict(schema_version=1, local_model=MODEL_NAME, applications=["personal"],
                                      ner_profile="compact", **settings)))
    policy.chmod(0o600)
    groups = defaultdict(Counter)
    times = []
    with closing(Revocations.initialize(directory / "ledger.sqlite")) as ledger:
        env = dict(KAVACH_PROFILE="high-assurance", KAVACH_REVOCATION_DB=str(ledger.path),
                   KAVACH_ASSIST_NER_DIR=str(compact.resolve()), KAVACH_ASSIST_POLICY_FILE=str(policy))
        with gateway(directory, model, extra_env=env) as (url, key, _), httpx.Client(
            base_url=url, timeout=100, trust_env=False
        ) as api:
            auth = {"Authorization": "Bearer " + credential(key, ledger, reveal=True)}
            for trial in range(rounds):
                pair = {}
                for index, (group, prompt, expected) in enumerate(TASKS):
                    contacts = {k: f"{k}.fixture{trial}x{index}@example.invalid" for k in ("a", "b")}
                    instruction, target = prompt.format(**contacts), expected.format(**contacts)
                    start = len(model.requests)
                    begin = perf_counter_ns()
                    response = api.post("/v1/chat/completions", headers=auth,
                                        json={"model": MODEL, "messages": [message(instruction)]})
                    times.append((perf_counter_ns()-begin) / 1e6)
                    requests = [r for r in model.requests[start:] if r["path"] == "/v1/chat/completions"]
                    if len(requests) != 1 or any(v.encode() in requests[0]["body"] for v in contacts.values()):
                        raise ValueError("Expected one protected local request")
                    row = groups[group]
                    row["attempts"] += 1
                    answer = response.json()["choices"][0]["message"]["content"] if response.is_success else ""
                    row["held"] += int(not response.is_success)
                    row["exact"] += int(answer == target)
                    row["correct_contact_counts"] += int(all(answer.count(v) == target.count(v) for v in contacts.values()))
                    if group in pair:
                        row["exact_pairs"] += int(pair[group] and answer == target)
                    pair[group] = answer == target
    total = Counter()
    for row in groups.values():
        total.update(row)
    return dict(groups=groups, totals=total, median_ms=round(median(times), 1),
                one_call_per_task=True, original_contacts_absent=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--compact", type=Path, required=True)
    parser.add_argument("--rounds", type=int, choices=range(1, 11), default=3)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        directory = Path(tmp)
        with real_model(args.model, directory, slots=1, threads=2) as model:
            modes = {"opaque": {}, "typed": {"local_semantic_aliases": True}}
            reports = {name: run(directory / name, model, args.compact, args.rounds, options)
                       for name, options in modes.items()}
    print(json.dumps(dict(model="Qwen2.5-0.5B", rounds=args.rounds, profiles=reports), indent=2))
