"""Measure first-use vault scopes through a warmed gateway and loopback echo."""

import argparse
import hashlib
import json
import math
import platform
import sqlite3
import statistics
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from evaluation.harness import CONTROL, ROOT, VALUES, gateway
from evaluation.synthetic_provider import fixture_provider, json_bytes
from kavach_prerouter.security import Scope, issue_token

CHAT_PATH = "/v1/chat/completions"
GROUPS = {
    "bank": (
        "Fictional reconciliation packet for a bank operations review.",
        "Transfer B-{row:04} | scheduled reconciliation | notify {email}.",
    ),
    "legal": (
        "Fictional counsel packet for a contract review.",
        "Schedule L-{row:04} | draft attachment index | notify {email}.",
    ),
    "personal": (
        "Fictional personal address book for a contact review.",
        "Contact P-{row:04} | permission noted in register | notify {email}.",
    ),
}


@dataclass(frozen=True)
class Scenario:
    name: str
    source: str
    seeded: tuple[bytes, ...]
    occurrences: int
    body: bytes


def scenario(name, source, values=()):
    return Scenario(
        name,
        source,
        tuple(value.encode("utf-8") for value in dict.fromkeys(values)),
        len(values),
        json_bytes({"model": "kavach-echo", "messages": [{"role": "user", "content": source}]}),
    )


def workloads(rows):
    aadhaar, pan, gstin, _ = VALUES
    identifiers = f"Aadhaar {aadhaar}; PAN ({pan}); GSTIN {gstin}. Neutral {CONTROL}."
    result = [scenario("short-control", f"Fictional control only. Neutral {CONTROL}.")]
    for group, (heading, line) in GROUPS.items():
        for unique in (False, True):
            names = [f"{group}.fixture.{row if unique else 0:04}@example.invalid" for row in range(rows)]
            records = [line.format(row=row, email=email) for row, email in enumerate(names)]
            source = "\n".join([heading, identifiers, *records])
            result.append(scenario(f"{group}-{'unique' if unique else 'repeated'}",
                                   source, (aadhaar, pan, gstin, *names)))
    return result


def compare_echo(case, response, call):
    response.raise_for_status()
    received = response.json()["choices"][0]["message"]["content"]
    if received != case.source:
        raise AssertionError(f"{case.name}: the authorized echo differed from the input")
    if call["method"] != "POST" or call["path"] != CHAT_PATH:
        raise AssertionError(f"{case.name}: unexpected provider route")
    if any(value in call["body"] for value in case.seeded):
        raise AssertionError(f"{case.name}: the provider received a seeded raw identifier")
    masked = json.loads(call["body"])["messages"][0]["content"]
    if CONTROL not in masked or (not case.seeded and masked != case.source):
        raise AssertionError(f"{case.name}: the neutral control changed at the provider")


def measure(cases, samples, warmups):
    measurements = {case.name: [] for case in cases}
    request_count = (samples + warmups) * len(cases)
    with TemporaryDirectory(prefix="kavach-vault-bench-") as directory, \
            fixture_provider() as local, fixture_provider() as external, \
            gateway(Path(directory), local, external) as (url, key, _), \
            httpx.Client(trust_env=False, timeout=30) as client:
        for iteration in range(samples + warmups):
            # Rotate the first case across rounds to share position and database growth effects.
            offset = iteration % len(cases)
            for case in cases[offset:] + cases[:offset]:
                sequence = len(local.requests)
                scope = Scope("benchmark-tenant", f"benchmark-matter-{sequence}", "benchmark-session")
                request = client.build_request(
                    "POST", url + CHAT_PATH, content=case.body,
                    headers={"Content-Type": "application/json", "Authorization": "Bearer " + issue_token(key, scope)},
                )
                started = time.perf_counter_ns()
                response = client.send(request)
                elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000

                if len(local.requests) != sequence + 1 or external.requests:
                    raise AssertionError(f"{case.name}: expected exactly one local request and zero external requests")
                compare_echo(case, response, local.requests[sequence])
                if iteration >= warmups:
                    measurements[case.name].append(elapsed_ms)
    return measurements, request_count


def summarize(case, timings):
    ordered = sorted(timings)
    p95 = ordered[math.ceil(0.95 * len(ordered)) - 1]
    return {
        "scenario": case.name,
        "request_bytes": len(case.body),
        "seeded_occurrences": case.occurrences,
        "seeded_unique": len(case.seeded),
        "samples": len(timings),
        "min_ms": round(ordered[0], 3),
        "p50_ms": round(statistics.median(timings), 3),
        "p95_ms": round(p95, 3),
        "max_ms": round(ordered[-1], 3),
        "samples_ms": [round(timing, 3) for timing in timings],
    }


def runtime():
    return {
        "head": (subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
                 if (ROOT / ".git").exists() else None),
        "source_sha256": {
            filename: hashlib.sha256((ROOT / "kavach_prerouter" / filename).read_bytes()).hexdigest()
            for filename in ("app.py", "protocol.py", "security.py")
        },
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "platform": platform.platform(),
        "packages": {name: version(name) for name in ("cryptography", "httpx", "maskflow-core", "uvicorn")},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=64, help="email rows per domain scenario")
    parser.add_argument("--samples", type=int, default=20, help="timed samples per scenario")
    parser.add_argument("--warmups", type=int, default=3, help="untimed warmups per scenario")
    args = parser.parse_args()
    if not 1 <= args.rows <= 1024 or args.samples < 1 or args.warmups < 0:
        parser.error("expected 1 to 1024 rows, positive samples and non-negative warmups")
    if ROOT != Path.cwd().resolve():
        parser.error("run in the checkout whose gateway will be benchmarked")
    cases = workloads(args.rows)
    fingerprint = runtime()
    started = datetime.now(timezone.utc).isoformat()
    measurements, request_count = measure(cases, args.samples, args.warmups)
    report = {
        "started_utc": started,
        "runtime": fingerprint,
        "method": "Fresh matter scope per request. Timed loopback POST through the running gateway, including receipt of the HTTP body. P95 is nearest rank.",
        "rows": args.rows,
        "warmups_per_scenario": args.warmups,
        "verified": {
            "exact_echoes": request_count,
            "local_provider_calls": request_count,
            "external_provider_calls": 0,
            "calls_with_seeded_raw_identifiers": 0,
        },
        "scenarios": [summarize(case, measurements[case.name]) for case in cases],
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
