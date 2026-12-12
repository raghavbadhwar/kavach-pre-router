"""Evaluate compact privacy, echo, credential and latency targets independently."""
import argparse
import json
from pathlib import Path

from evaluation.coverage_gate import compare

CREDENTIAL_LABELS = {"password", "pin", "api_key", "http_cookie", "cvv", "creditcardcvv"}


def evaluate(root):
    def read(name):
        return json.loads((root / f"{name}.json").read_bytes())

    checks = {}
    pages = set()
    for dataset in ("nv", "ai", "fresh-nv", "fresh-ai"):
        prefix, _, source = dataset.rpartition("-")
        stage = f"{prefix}-" if prefix else ""
        new = read(f"{stage}new-{source}")
        result = compare(read(f"{stage}base-{source}"), new)
        if pages.intersection(new["page_sha256"]):
            raise ValueError("reused source page")
        pages.update(new["page_sha256"])
        t = new["totals"]
        if t["processed_rows"] + t.get("held_rows", 0) != 500:
            raise ValueError("expected 500 source records per dataset")
        checks[f"{dataset}_coverage"] = result["passed"]
        checks[f"{dataset}_echo"] = 99 * t["processed_rows"] <= 100 * t["exact_echo"] <= 100 * t["processed_rows"]
        secrets = [counts for label, counts in new["by_label"].items()
                   if label.lower() in CREDENTIAL_LABELS]
        checks[f"{dataset}_credentials"] = bool(secrets) and all(
            counts.get("full", 0) > 0 and not counts.get("missed") and not counts.get("partial")
            for counts in secrets
        )
    prior, challenge = read("base-credentials"), read("new-credentials")
    if prior["fixture_sha256"] != challenge["fixture_sha256"]:
        raise ValueError("credential fixture changed")
    t = challenge["totals"]
    checks["credentials"] = t["full"] == t["private"] == 120 and not t.get("held")
    alternate = read("alternate")
    if alternate["fixture_sha256"] != read("blind")["fixture_sha256"]:
        raise ValueError("alternate fixture changed")
    t = alternate["totals"]
    checks["alternate_credentials"] = t["full"] == t["private"] == 120 and not t.get("held")
    latency = read("new-time")
    for name in ("contact", "task", "memo"):
        sample = latency[name]
        checks[name] = sample["pairs"] == sample["exact"] == 300 and 0 <= sample["p95_ms"] < 30
    return checks


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    checks = evaluate(parser.parse_args().directory)
    print(json.dumps(checks, indent=2))
    raise SystemExit(0 if all(checks.values()) else 1)
