"""Independently recalculate the qualification workload from the raw paired timings."""

import argparse
from collections import Counter
from datetime import datetime
import json
import math
from pathlib import Path

from evaluation.capture_environment import release_commit, sha256, source_hash
from evaluation.qualification.deployment import launch_arguments, selected


WORKLOAD_SHA256 = "dc6f9b3a5de930abc51ff6f156d57d01c377a7a9dcfe122738cea60dc05df33a"


def ensure(check, message):
    if not check:
        raise ValueError(message)


def verify(directory, checkout, deployment=None):
    def read(name):
        return json.loads((directory / name).read_text())

    env, report, progress = (read(name) for name in ("environment.json", "report.json", "progress.json"))
    ensure(progress["state"] == "complete", "The measurement did not finish.")
    ensure(source_hash(checkout) == env["gateway_source_sha256"] == report["source_sha256"]
           and report["source_unchanged"], "Gateway source mismatch.")
    for module in ("load.py", "load_cases.py", "load_provider.py"):
        ensure(sha256(checkout / "evaluation/qualification" / module) == env["soak_sources_sha256"][module],
               f"Different measurement implementation in {module}.")
    if deployment is not None or "deployment" in env or "deployment" in report:
        ensure(deployment is not None and env.get("deployment") == report.get("deployment") == deployment.evidence(),
               "Timing deployment does not match the pinned launch profile.")
        ensure(sha256(checkout / "evaluation/qualification/deployment.py") == env["soak_sources_sha256"]["deployment.py"],
               "Timing deployment helper differed from the frozen launcher.")
    ensure(release_commit(checkout, "HEAD") == env["release_base_commit"], "Different checkout revision.")
    ensure(env["workload_sha256"] == report["workload_sha256"] == WORKLOAD_SHA256, "Different workload fingerprints.")
    ensure(report["profile"] == "high-assurance" and report["clients"] == 16 and report["tenants"] == 4
           and report["request_bytes"] == 4096 and report["round_interval_seconds"] == 1
           and report["warmup_rounds"] == 5 and report["nearest_rank"], "Different workload settings.")
    ensure(report["domains"] == ["banking", "legal", "personal"], "Different domain rotation.")
    arguments = env["invoke_arguments"]
    seconds = int(arguments[arguments.index("--seconds") + 1])
    rounds = seconds + 1
    elapsed = report["duration_seconds"]
    wall = (datetime.fromisoformat(report["completed_utc"]) - datetime.fromisoformat(report["started_utc"])).total_seconds()
    ensure(math.isfinite(elapsed) and elapsed >= seconds > 0 and wall >= seconds and report["rounds"] == rounds,
           "Incomplete timed interval.")

    observed = Counter()
    added = []
    with (directory / "pairs.jsonl").open() as data:
        for line in data:
            record = json.loads(line)
            wave, client = divmod(len(added), 16)
            ensure(record["round"] == wave and record["client"] == client, "Missing or repeated client sample.")
            ensure(record["domain"] == report["domains"][(wave + client) % 3], "Incorrect domain rotation.")
            ensure(record["first_route"] == ("gateway" if wave % 2 else "direct"), "Incorrect route order.")
            for route in ("gateway", "direct"):
                elapsed_ms = record[route + "_ms"]
                ensure(type(elapsed_ms) in (int, float) and math.isfinite(elapsed_ms) and elapsed_ms > 0,
                       "Invalid request time.")
                observed[route + "_" + str(record[route + "_status"])] += 1
                ensure(record[route + "_verdict"] == "match", "Unmatched client answer.")
            delta = record["gateway_ms"] - record["direct_ms"]
            ensure(math.isclose(delta, record["added_ms"], abs_tol=1e-9), "Invalid per-request delta.")
            added.append(delta)
    total = rounds * 16
    ensure(len(added) == report["pairs"] == total and observed == report["http_statuses"]
           and observed == {"gateway_200": total, "direct_200": total}, "Status or sample count mismatch.")
    counts = report["actual_provider_attempts_by_phase"]
    for route in ("direct", "gateway"):
        ensure(counts[route] == total and counts["warmup_" + route] == 5 * 16, "Provider attempt count mismatch.")
    ensure(not report["unexpected_outcomes"] and report["simulated_external_attempts"] == 0, "Unexpected dispatch.")
    workers = int(arguments[arguments.index("--gateway-workers") + 1]) if "--gateway-workers" in arguments else 1
    blocking = int(arguments[arguments.index("--blocking-workers") + 1]) if "--blocking-workers" in arguments else 4
    if "server_worker_pids" in report:
        ensure(report["gateway_workers"] == workers and len(set(report["server_worker_pids"])) == workers
               and report["server_workers_unchanged"]
               and report.get("blocking_workers_per_process", 4) == blocking, "Gateway worker configuration mismatch.")
    if deployment is not None:
        ensure(workers == deployment.workers and blocking == deployment.blocking_workers
               and "server_worker_pids" in report, "Timing process count differs from the pinned deployment.")
    scope, capacity, outage = (report[key] for key in ("scope_probe", "capacity_probe", "outage_probe"))
    ensure(scope["verified"] and scope["owner_restored"] and scope["outsider_status"] == 422
           and scope["same_labels"], "Cross-tenant probe failed.")
    ensure(capacity["verified"] and capacity["provider_attempts"] == counts["capacity_probe"] == 16
           and capacity["additional_status"] == 429 and capacity["readiness_status"] == 200
           and capacity["sanitized"], "Shared capacity probe failed.")
    ensure(outage["status"] == 502 and outage["sanitized"] and outage["recovery_status"] == 200
           and outage["recovery_matched"] and outage["local_attempts"] == counts["induced_outage"] == 1
           and counts["outage_recovery"] == 1 and outage["external_attempts"] == 0,
           "Outage or recovery probe failed.")
    added.sort()
    results = {}
    for label, q in (("p95", .95), ("p99", .99)):
        results[label] = added[math.ceil(q * total) - 1]
        ensure(math.isclose(report["percentiles_ms"]["added"][label], results[label], abs_tol=1e-9),
               "Published quantile differs from raw samples.")
    duration_met = elapsed >= 1800 and seconds >= 1800
    ensure(report["qualifying_duration"] == duration_met and report["latency_eligible"] == duration_met,
           "Duration eligibility differs from the recorded workload.")
    return {"candidate_commit": env["release_base_commit"], "pairs": total, "duration_seconds": elapsed,
            "added_ms": results, "duration_met": duration_met,
            "latency_limits_met": results["p95"] <= 50 and results["p99"] <= 150,
            "raw_sha256": sha256(directory / "pairs.jsonl"), "workload_sha256": report["workload_sha256"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    launch_arguments(parser)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--checkout", type=Path, default=Path.cwd())
    args = parser.parse_args()
    try:
        verdict = verify(args.directory, args.checkout, selected(args, args.checkout))
    except (KeyError, OSError, ValueError) as error:
        parser.exit(1, str(error) + "\n")
    print(json.dumps(verdict, indent=2))
