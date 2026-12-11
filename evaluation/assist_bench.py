"""Measure synthetic assist masking and reply checks locally.

Run from the checkout: PYTHONPATH=. .venv/bin/python evaluation/assist_bench.py
No provider or network is used. Values and credentials are synthetic; temporary
vault files are deleted on exit. Timings use a warmed, reused actor and release.
"""

import argparse
import json
import platform
import statistics
import tempfile
import time
from pathlib import Path

from evaluation.privacy_replay import CORPUS, coverage
from kavach_prerouter.codex_privacy import check_reply, mask_prompt
from kavach_prerouter.revocations import Revocations
from kavach_prerouter.security import Scope, Vault, authenticate, issue_token


def measure(call, samples):
    call()  # Warm detection and the vault before timing.
    cpu, wall = [], []
    for _ in range(samples):
        start_cpu, start_wall = time.process_time_ns(), time.perf_counter_ns()
        call()
        cpu.append((time.process_time_ns() - start_cpu) / 1e6)
        wall.append((time.perf_counter_ns() - start_wall) / 1e6)
    return {"cpu_median_ms": round(statistics.median(cpu), 3),
            "wall_median_ms": round(statistics.median(wall), 3),
            "cpu_samples_ms": [round(value, 3) for value in cpu],
            "wall_samples_ms": [round(value, 3) for value in wall]}


def context_examples(scope, vault):
    """Direct span diagnostic on the English subset of the public development set."""
    report = []
    for case in json.loads(CORPUS.read_text()):
        if not case["text"].isascii():
            continue
        masked = mask_prompt(scope, None, case["text"], [], vault)
        labels = coverage(case, masked, vault, scope)
        echo = check_reply(scope, None, masked, masked, vault)
        report.append({"id": case["id"], "exact": echo["answer"] == case["text"],
                       **{group: [label["state"] for label in entries] for group, entries in labels.items()}})
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=10)
    args = parser.parse_args()
    if args.samples < 10:
        parser.error("--samples must be at least 10")
    scenarios = []
    with tempfile.TemporaryDirectory(prefix="kavach-assist-bench-") as directory:
        root = Path(directory)
        ledger = Revocations.initialize(root / "revocations.sqlite")
        try:
            key = b"s" * 32
            claims = Scope("synthetic-tenant", "synthetic-matter", "synthetic-session",
                           domain="privacy", task="assist", actor="synthetic-actor", application="personal",
                           capabilities=frozenset({"submit", "reveal"}))
            token = issue_token(key, claims, revocations=ledger)
            scope = authenticate(key, "Bearer " + token, ledger)
            vault = Vault(root / "vault.db", b"v" * 32, revocations=ledger)
            examples = context_examples(scope, vault)
            release = "assist-benchmark"
            for name, rows in (("short", 1), ("medium", 32), ("large", 128)):
                for distinct, varied in ((False, False), (True, False), (True, True)):
                    source = "\n".join(
                        f"Please contact person.{i if distinct else 0:04}@example.invalid about the meeting"
                        + (f" in room {i}" if varied else "") + "."
                        for i in range(rows))
                    mask = lambda: mask_prompt(scope, release, source, [], vault, allow_history=True)
                    masked = mask()
                    reply = lambda: check_reply(scope, release, masked, masked, vault)
                    assert reply()["answer"] == source
                    scenarios.append({"size": name, "bytes": len(source.encode()), "occurrences": rows,
                                      "distinct": distinct, "varied_context": varied,
                                      "mask_prompt": measure(mask, args.samples),
                                      "check_reply": measure(reply, args.samples)})
        finally:
            ledger.close()
    print(json.dumps({"python": platform.python_version(), "samples": args.samples,
                      "method": "warmed reused actor/release; CPU and wall time; no provider",
                      "public_ascii_examples": examples, "scenarios": scenarios}, indent=2))


if __name__ == "__main__":
    main()
