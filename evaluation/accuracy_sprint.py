"""Evaluate compact privacy, echo, credential and latency targets independently."""
import argparse
import json
import re
from pathlib import Path

from evaluation.coverage_gate import compare

CREDENTIAL_LABELS = {"password", "pin", "api_key", "http_cookie", "cvv", "creditcardcvv"}
COMMIT_SHA = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")


def _regression(report):
    from evaluation.check_v7 import complete

    shards = report.get("shards", [])
    commit = report.get("tested_commit")
    return (report.get("ok") is True and report.get("mode") == "regression"
            and report.get("checkout_stable") is True
            and isinstance(commit, str) and COMMIT_SHA.fullmatch(commit) is not None
            and report.get("failed") == report.get("skipped") == 0
            and complete(shards) and report.get("passed") == sum(s["passed"] for s in shards))


def evaluate(root, *, v7=False):
    checks = {}

    def read(name, *, candidate=False):
        report = json.loads((root / f"{name}.json").read_bytes())
        if v7 and candidate and "candidate_commit" in report:
            commit = report["candidate_commit"]
            checks["candidate_commit"] = (
                checks.get("candidate_commit", True) and isinstance(commit, str)
                and COMMIT_SHA.fullmatch(commit) is not None and commit == regression.get("tested_commit")
            )
        return report

    regression = read("regression") if v7 else None
    pages = set()
    datasets = ("nv", "ai", "fresh-nv", "fresh-ai")
    if v7:
        datasets += ("confirm-nv", "confirm-ai", "locked-nv", "locked-ai")
    for dataset in datasets:
        prefix, _, source = dataset.rpartition("-")
        stage = f"{prefix}-" if prefix else ""
        new = read(f"{stage}new-{source}", candidate=True)
        result = compare(read(f"{stage}base-{source}"), new)
        if pages.intersection(new["page_sha256"]):
            raise ValueError("reused source page")
        pages.update(new["page_sha256"])
        t = new["totals"]
        if t["processed_rows"] + t.get("held_rows", 0) != 500:
            raise ValueError("expected 500 source records per dataset")
        checks[f"{dataset}_coverage"] = result["passed"]
        checks[f"{dataset}_echo"] = 99 * t["processed_rows"] <= 100 * t["exact_echo"] <= 100 * t["processed_rows"]
        if v7:
            processed, held = t["processed_rows"], t.get("held_rows", 0)
            checks[f"{dataset}_completion"] = type(processed) is type(held) is int and 475 <= processed <= 500
            other, hidden = t.get("other_chars"), t.get("other_chars_hidden")
            checks[f"{dataset}_unlabelled_masking"] = (
                type(other) is type(hidden) is int and 0 <= 20 * hidden <= other
            )
        secrets = [counts for label, counts in new["by_label"].items()
                   if label.lower() in CREDENTIAL_LABELS]
        checks[f"{dataset}_credentials"] = bool(secrets) and all(
            counts.get("full", 0) > 0 and not counts.get("missed") and not counts.get("partial")
            for counts in secrets
        )
    prior, challenge = read("base-credentials"), read("new-credentials", candidate=True)
    if prior["fixture_sha256"] != challenge["fixture_sha256"]:
        raise ValueError("credential fixture changed")
    t = challenge["totals"]
    checks["credentials"] = t["full"] == t["private"] == 120 and not t.get("held")
    alternate = read("alternate", candidate=True)
    if alternate["fixture_sha256"] != read("blind")["fixture_sha256"]:
        raise ValueError("alternate fixture changed")
    t = alternate["totals"]
    checks["alternate_credentials"] = t["full"] == t["private"] == 120 and not t.get("held")
    timings = [("", "new-time", 300)]
    if v7:
        base, candidate = read("base-challenge"), read("new-challenge", candidate=True)
        digest = base["fixture_sha256"]
        if (not re.fullmatch(r"[0-9a-f]{64}", digest) or candidate["fixture_sha256"] != digest
                or digest in (challenge["fixture_sha256"], alternate["fixture_sha256"])):
            raise ValueError("invalid or reused challenge fixture")
        for report in (base, candidate):
            if report["totals"]["rows"] != 132 or report["totals"]["private"] != 120:
                raise ValueError("expected 132 rows and 120 credentials")
        t = candidate["totals"]
        checks["challenge_credentials"] = t["full"] == 120 and not any(
            t.get(k) for k in ("held", "held_private", "partial", "missed")
        )
        checks["regression"] = _regression(regression)
        before, after = read("base-cli"), read("new-cli", candidate=True)
        checks["cli_speed"] = (before["calls"] == after["calls"] >= 20
                               and 0 < after["median_ms"] < before["median_ms"]
                               and after["median_ms"] <= after["p95_ms"] < before["p95_ms"])
        chat = read("chat-new", candidate=True)
        for role in ("agent", "human"):
            valid, invalid = chat[role], chat[f"{role}_invalid"]
            checks[f"{role}_replies"] = (
                all(valid.get(k) == 20 for k in ("attempts", "one_dispatch", "public_count_retained",
                                                 "value_only_one_token", "raw_value_absent", "exact_reply"))
                and (role == "human" or valid.get("agent_raw_value_absent") == 20)
                and invalid["attempts"] == invalid["one_dispatch"] == invalid["value_only_one_token"] == 2
                and invalid["modified_rejected"] == invalid["unissued_rejected"] == 1
            )
        timings.append(("changed_", "new-changed", 100))
    for prefix, filename, pairs in timings:
        latency = read(filename, candidate=True)
        for name in ("contact", "task", "memo"):
            sample = latency[name]
            checks[prefix + name] = sample["pairs"] == sample["exact"] == pairs and 0 <= sample["p95_ms"] < 30
    return checks


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--v7", action="store_true",
                        help="Also require V7 confirmation, completion, masking, challenge and regression checks.")
    args = parser.parse_args()
    checks = evaluate(args.directory, v7=args.v7)
    print(json.dumps(checks, indent=2))
    raise SystemExit(0 if all(checks.values()) else 1)
