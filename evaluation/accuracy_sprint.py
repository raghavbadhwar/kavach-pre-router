"""Evaluate compact privacy, echo, credential and latency targets independently."""
import argparse
import json
from pathlib import Path

from evaluation.coverage_gate import compare


def evaluate(root):
    def read(name):
        return json.loads((root / f"{name}.json").read_bytes())

    checks = {}
    for dataset in ("nv", "ai"):
        new = read(f"new-{dataset}")
        result = compare(read(f"base-{dataset}"), new)
        t = new["totals"]
        if t["processed_rows"] + t.get("held_rows", 0) != 500:
            raise ValueError("expected 500 source records per dataset")
        checks[f"{dataset}_coverage"] = result["passed"]
        checks[f"{dataset}_echo"] = 99 * t["processed_rows"] <= 100 * t["exact_echo"] <= 100 * t["processed_rows"]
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
