"""Run the 16-client socket soak and retain the paired direct-provider timings."""

import argparse
import asyncio
import contextlib
import json
import math
import os
import re
import threading
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from evaluation.capture_environment import capture, sha256, source_hash
from evaluation.harness import ROOT, create_keys, service, unused_port
from evaluation.qualification.deployment import gateway_launch, launch_arguments, selected
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.security import TOKEN, Scope, issue_token

from .load_cases import (
    CLIENTS, HIGH_ASSURANCE, MODEL, MODEL_PATH, REQUEST_BYTES, STRUCTURAL, body_for, cases_for_clients, workload_hash,
)
from .load_provider import provider

SOAK_SECONDS = 1800
WARMUP_ROUNDS = 5
INTERVAL_SECONDS = 1.0
LIMITS_MS = {"p95": 50.0, "p99": 150.0}


def utc():
    return datetime.now(timezone.utc).isoformat()


def percentile(values, quantile):
    ordered = sorted(values)
    return ordered[math.ceil(quantile * len(ordered)) - 1]


def write_json(path, body):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def stable(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def assistant_text(response):
    return response.json()["choices"][0]["message"]["content"]


def server_pids(log):
    output = log.read_text(encoding="utf-8")
    return sorted({int(match) for match in re.findall(r"Started server process \[(\d+)\]", output)})


@contextlib.contextmanager
def candidate(directory, profile, local, external, worker_count=1, blocking_workers=4, *, deployment=None):
    key = create_keys(directory)
    revocations = None
    try:
        from kavach_prerouter.revocations import Revocations
    except ImportError:
        if profile == HIGH_ASSURANCE:
            raise RuntimeError("The candidate has no qualification credential ledger.") from None
    else:
        revocations = Revocations.initialize(directory / "credentials.db")
    port = unused_port()
    url = f"http://127.0.0.1:{port}"
    env = {
        **{name: value for name, value in os.environ.items() if not name.startswith("KAVACH_")},
        "KAVACH_PROFILE": profile,
        "KAVACH_GATEWAY_SIGNING_KEY_FILE": str(directory / "signing.key"),
        "KAVACH_STORAGE_KEY_FILE": str(directory / "storage.key"),
        "KAVACH_REVOCATION_DB": str(directory / "credentials.db"),
        "KAVACH_DB": str(directory / "vault.db"),
        "KAVACH_LOCAL_URL": local.url,
        "KAVACH_SYNTHETIC_EXTERNAL_URL": external.url,
        "KAVACH_MODELS": MODEL,
        "KAVACH_BLOCKING_WORKERS": str(blocking_workers),
        "PYTHONPATH": str(ROOT),
    }
    command, env = gateway_launch(ROOT, port, env, deployment, workers=worker_count)
    log = directory / "gateway.log"
    with service(command, ROOT, env, url, "/readyz", log) as process:
        deadline = time.monotonic() + 30
        while len(server_pids(log)) < worker_count and time.monotonic() < deadline and process.poll() is None:
            time.sleep(0.05)
        workers = server_pids(log)
        if len(workers) != worker_count or process.poll() is not None:
            raise RuntimeError("The candidate did not start the requested gateway worker count.")
        yield url, key, revocations, process.pid


def credential(key, ledger, profile, case, ttl):
    args = (case.tenant, case.matter, case.session)
    if profile == STRUCTURAL:
        return issue_token(key, Scope(*args), ttl=ttl)
    scope = Scope(*args, domain=case.domain, task=case.task,
                  actor=f"fixture-client-{case.client:02d}", capabilities=frozenset({"submit", "reveal"}))
    return issue_token(key, scope, ttl=ttl, revocations=ledger)


@dataclass(frozen=True, slots=True)
class Observation:
    elapsed_ms: float
    status: int | None
    verdict: str


async def post(client, url, case, headers, expected, profile, *, qualified_gateway=False):
    request = client.build_request("POST", url + MODEL_PATH, content=case.body, headers=headers)
    started = time.perf_counter_ns()
    try:
        response = await client.send(request)
    except httpx.HTTPError:
        return Observation((time.perf_counter_ns() - started) / 1_000_000, None, "http_error")
    elapsed = (time.perf_counter_ns() - started) / 1_000_000
    if response.status_code != 200:
        return Observation(elapsed, response.status_code, "unexpected_status")
    try:
        result = assistant_text(response)
        if profile == HIGH_ASSURANCE:
            result = stable(json.loads(result))
            if qualified_gateway and response.json().get("kavach_verification") != {
                "task": case.task, "state": "model_confirmed",
            }:
                return Observation(elapsed, response.status_code, "unconfirmed_provider_output")
    except (TypeError, KeyError, ValueError, IndexError):
        return Observation(elapsed, response.status_code, "malformed_output")
    return Observation(elapsed, response.status_code, "match" if result == expected else "unexpected_output")


def validate_capture(cases, local, phase, profile, forbidden):
    expected = Counter(case.body for case in cases)
    if phase == "direct":
        return (Counter(raw for path, raw in local.calls if path == MODEL_PATH) == expected)
    provider_cases = Counter()
    for path, raw in local.calls:
        if any(value in raw for value in forbidden):
            raise AssertionError("Gateway dispatch disclosed a forbidden synthetic fact.")
        if path != MODEL_PATH:
            return False
        try:
            projected = json.loads(raw)["messages"][-1]["content"]
            if profile == HIGH_ASSURANCE:
                projected = stable(json.loads(projected))
        except (TypeError, KeyError, ValueError, IndexError):
            return False
        if profile == HIGH_ASSURANCE:
            provider_cases[projected] += 1
    if profile == HIGH_ASSURANCE:
        return provider_cases == Counter(stable(case.facts) for case in cases)
    return len(local.calls) == len(cases)


async def exercise_failure(client, url, local, external, case, headers, expected, profile):
    local.switch("induced_outage", failure=True)
    response = await client.post(url + MODEL_PATH, content=case.body, headers=headers)
    body = response.json()
    sanitized = response.status_code == 502 and body.get("error", {}).get("code") == "provider_error" and (
        "failure.fixture@example.invalid" not in response.text and case.contact not in response.text
    )
    failed_attempts = len(local.calls)
    local.switch("outage_recovery")
    recovered = await post(client, url, case, headers, expected, profile, qualified_gateway=profile == HIGH_ASSURANCE)
    return {
        "status": response.status_code,
        "sanitized": sanitized,
        "local_attempts": failed_attempts,
        "recovery_status": recovered.status,
        "recovery_matched": recovered.verdict == "match" and len(local.calls) == 1,
        "external_attempts": len(external.requests),
    }


async def scope_negative(client, url, local, owner, outside, authorization, format_expected):
    local.switch("scope_owner")
    owner_reply = await post(client, url, owner, authorization[owner.client, owner.domain], format_expected, STRUCTURAL)
    if owner_reply.verdict != "match" or len(local.calls) != 1:
        return {"verified": False}
    content = json.loads(local.calls[0][1])["messages"][-1]["content"]
    token = TOKEN.search(content)
    if token is None:
        return {"verified": False}
    local.switch("scope_outsider", forced_text=token.group())
    response = await client.post(url + MODEL_PATH, content=outside.body, headers=authorization[outside.client, outside.domain])
    return {"verified": response.status_code == 422 and owner.contact not in response.text,
            "status": response.status_code, "same_labels": owner.matter == outside.matter and owner.session == outside.session}


async def qualified_scope_negative(client, url, local, owner, outside, authorization):
    # This separate deliberate fixture response probes reveal authorization.
    # The scored waves carry the ordinary task fixtures and remain 4096 bytes.
    local.switch("scope_owner")
    response = await client.post(
        url + MODEL_PATH,
        content=body_for(owner.source + "\nReference: " + owner.contact),
        headers=authorization[owner.client, owner.domain],
    )
    if response.status_code != 200 or len(local.calls) != 1:
        return {"verified": False, "owner_status": response.status_code}
    raw = local.calls[0][1]
    projected = json.loads(json.loads(raw)["messages"][-1]["content"])
    reference = projected.get("reference", "")
    owner_restored = (json.loads(assistant_text(response)).get("reference") == owner.contact
                      and response.json().get("kavach_verification") == {"task": owner.task, "state": "model_confirmed"})
    if not TOKEN.fullmatch(reference) or owner.contact.encode() in raw:
        return {"verified": False, "owner_restored": owner_restored}
    local.switch("scope_outsider", forced_text=stable({"reference": reference}))
    denied = await client.post(
        url + MODEL_PATH, content=outside.body, headers=authorization[outside.client, outside.domain],
    )
    return {
        "verified": owner_restored and denied.status_code == 422 and owner.contact not in denied.text,
        "owner_restored": owner_restored, "outsider_status": denied.status_code,
        "same_labels": owner.matter == outside.matter and owner.session == outside.session,
    }


async def exercise_capacity(workers, url, local, cases, authorization, expectations):
    # The deliberate provider wait applies only to this unscored overflow probe.
    release = threading.Event()
    local.switch("capacity_probe", hold=release)
    in_flight = [asyncio.create_task(
        post(workers[index], url, case, authorization[index, case.domain], expectations[index, case.domain], HIGH_ASSURANCE,
             qualified_gateway=True)
    ) for index, case in enumerate(cases)]
    additional_status, readiness_status, retry_after, sanitized = None, None, None, False
    try:
        deadline = time.monotonic() + 10
        while len(local.calls) < CLIENTS and time.monotonic() < deadline and not any(job.done() for job in in_flight):
            await asyncio.sleep(0.01)
        if len(local.calls) == CLIENTS:
            extra = await workers[0].post(url + MODEL_PATH, content=cases[0].body,
                                          headers=authorization[0, cases[0].domain])
            additional_status, retry_after = extra.status_code, extra.headers.get("retry-after")
            sanitized = extra.json().get("error", {}).get("code") == "gateway_busy" and cases[0].contact not in extra.text
            readiness_status = (await workers[0].get(url + "/readyz")).status_code
    finally:
        release.set()
    completed = await asyncio.gather(*in_flight)
    verified = (additional_status == 429 and retry_after == "1" and sanitized and readiness_status == 200
                and len(local.calls) == CLIENTS and all(result.verdict == "match" for result in completed))
    return {
        "verified": verified, "provider_attempts": len(local.calls), "additional_status": additional_status,
        "readiness_status": readiness_status, "retry_after": retry_after, "sanitized": sanitized,
    }


async def run_soak(url, key, ledger, local, external, clients, seconds, profile, output, dataset):
    setup_headers = {"Content-Type": "application/json"}
    authorization = {(case.client, case.domain): {
        **setup_headers, "Authorization": "Bearer " + credential(key, ledger, profile, case, seconds + 360),
    } for cases in clients for case in cases}
    expectations = {(case.client, case.domain): case.expected(profile) if profile == STRUCTURAL
                    else stable(json.loads(case.expected(profile))) for cases in clients for case in cases}
    forbidden = {case.contact.encode() for cases in clients for case in cases}
    if profile == HIGH_ASSURANCE:
        forbidden.update(case.private_label.encode() for cases in clients for case in cases)

    statuses = Counter()
    errors = Counter()
    timing = {metric: [] for metric in ("direct", "gateway", "added", "lag")}
    rounds = math.ceil(seconds / INTERVAL_SECONDS) + 1
    async with contextlib.AsyncExitStack() as stack:
        workers = [await stack.enter_async_context(httpx.AsyncClient(trust_env=False, timeout=20.0))
                   for _ in range(CLIENTS)]
        initial = clients[0][0]
        outage = await exercise_failure(workers[0], url, local, external, initial, authorization[0, initial.domain],
                                         expectations[0, initial.domain], profile)
        if not outage["recovery_matched"]:
            raise RuntimeError(f"Initial {profile} request could not complete its outage/recovery probe: {outage!r}")
        if profile == STRUCTURAL:
            scope_probe = await scope_negative(workers[0], url, local, initial, clients[4][0], authorization,
                                               expectations[0, initial.domain])
        else:
            scope_probe = await qualified_scope_negative(workers[0], url, local, clients[0][2], clients[4][2], authorization)
        if not scope_probe["verified"] or external.requests:
            raise AssertionError(f"Scope or destination isolation failed before the soak: {scope_probe!r}")
        capacity = None
        if profile == HIGH_ASSURANCE:
            cases = tuple(group[index % len(group)] for index, group in enumerate(clients))
            capacity = await exercise_capacity(workers, url, local, cases, authorization, expectations)
            if not capacity["verified"] or external.requests:
                raise RuntimeError(f"Admission backpressure did not pass the real socket probe: {capacity!r}")

        async def wave(cases, phase, measured):
            local.switch(phase if measured else f"warmup_{phase}")
            server = url if phase == "gateway" else local.url
            observations = await asyncio.gather(*(
                post(workers[index], server, case,
                     authorization[index, case.domain] if phase == "gateway" else setup_headers,
                     expectations[index, case.domain], profile,
                     qualified_gateway=profile == HIGH_ASSURANCE and phase == "gateway")
                for index, case in enumerate(cases)
            ))
            capture_ok = validate_capture(cases, local, phase, profile, forbidden)
            if external.requests:
                raise AssertionError("A soak request reached the simulated external provider.")
            if not measured and (not capture_ok or any(obs.verdict != "match" for obs in observations)):
                status = dict(Counter((obs.status, obs.verdict) for obs in observations))
                raise RuntimeError(f"Invalid {profile} warm-up wave {phase}: {status!r}, capture matches: {capture_ok}")
            if measured and not capture_ok:
                errors[f"{phase}_capture_mismatch"] += 1
            return observations

        for round_index in range(-WARMUP_ROUNDS, 0):
            cases = tuple(group[(index + round_index) % len(group)] for index, group in enumerate(clients))
            order = ("direct", "gateway") if round_index % 2 == 0 else ("gateway", "direct")
            for phase in order:
                await wave(cases, phase, False)

        started_at = utc()
        started = time.monotonic()
        write_json(output / "progress.json", {"state": "measuring", "started_utc": started_at, "rounds": 0})
        with (output / "pairs.jsonl").open("x", encoding="utf-8") as raw:
            for round_index in range(rounds):
                due = started + round_index * INTERVAL_SECONDS
                await asyncio.sleep(max(0, due - time.monotonic()))
                lag_ms = max(0, time.monotonic() - due) * 1000
                timing["lag"].append(lag_ms)
                cases = tuple(group[(index + round_index) % len(group)] for index, group in enumerate(clients))
                order = ("direct", "gateway") if round_index % 2 == 0 else ("gateway", "direct")
                paired = {phase: await wave(cases, phase, True) for phase in order}
                for index, case in enumerate(cases):
                    direct, via = paired["direct"][index], paired["gateway"][index]
                    delta = via.elapsed_ms - direct.elapsed_ms
                    timing["direct"].append(direct.elapsed_ms)
                    timing["gateway"].append(via.elapsed_ms)
                    timing["added"].append(delta)
                    for phase, observation in (("direct", direct), ("gateway", via)):
                        statuses[f"{phase}_{observation.status}"] += 1
                        if observation.verdict != "match":
                            errors[f"{phase}_{observation.verdict}"] += 1
                    raw.write(json.dumps({
                        "round": round_index, "client": index, "domain": case.domain, "first_route": order[0],
                        "direct_ms": direct.elapsed_ms, "gateway_ms": via.elapsed_ms, "added_ms": delta,
                        "direct_status": direct.status, "gateway_status": via.status, "schedule_lag_ms": lag_ms,
                        "direct_verdict": direct.verdict, "gateway_verdict": via.verdict,
                    }, separators=(",", ":")) + "\n")
                raw.flush()
                if round_index % 30 == 0:
                    write_json(output / "progress.json", {
                        "state": "measuring", "started_utc": started_at, "rounds": round_index + 1,
                        "elapsed_seconds": time.monotonic() - started, "errors": errors,
                    })
        elapsed_seconds = time.monotonic() - started
        completed_at = utc()

    percentiles = {metric: {"p50": percentile(values, .50), "p95": percentile(values, .95),
                           "p99": percentile(values, .99), "max": max(values)} for metric, values in timing.items()}
    valid = not errors and not external.requests
    return {
        "started_utc": started_at, "completed_utc": completed_at, "duration_seconds": elapsed_seconds,
        "qualifying_duration": elapsed_seconds >= SOAK_SECONDS and seconds >= SOAK_SECONDS,
        "method": "Sixteen parallel POSTs per route wave. Routes alternate order each round. Same synthetic responder, same original 4096-byte request per pair, direct comparison bypasses protection only as an operator-generated fixture.",
        "profile": profile, "clients": CLIENTS, "tenants": 4, "request_bytes": REQUEST_BYTES, "domains": list(dataset),
        "round_interval_seconds": INTERVAL_SECONDS, "warmup_rounds": WARMUP_ROUNDS,
        "target_gateway_requests_per_second": CLIENTS / INTERVAL_SECONDS,
        "rounds": rounds, "pairs": len(timing["added"]), "gateway_requests_per_second": len(timing["added"]) / elapsed_seconds,
        "http_statuses": statuses, "unexpected_outcomes": errors, "actual_provider_attempts_by_phase": local.counts,
        "simulated_external_attempts": len(external.requests), "outage_probe": outage, "scope_probe": scope_probe,
        "capacity_probe": capacity,
        "percentiles_ms": percentiles, "nearest_rank": True,
        "latency_eligible": valid and elapsed_seconds >= SOAK_SECONDS and seconds >= SOAK_SECONDS,
        "latency_limits_ms": LIMITS_MS,
        "latency_threshold_met": {rank: valid and percentiles["added"][rank] <= limit for rank, limit in LIMITS_MS.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    launch_arguments(parser)
    parser.add_argument("--profile", choices=(STRUCTURAL, HIGH_ASSURANCE), default=HIGH_ASSURANCE)
    parser.add_argument("--gateway-workers", type=int, choices=(1, 2, 4))
    parser.add_argument("--blocking-workers", type=int, choices=(1, 2, 4),
                        help="maximum simultaneous blocking operations per gateway process")
    parser.add_argument("--seconds", type=int, default=SOAK_SECONDS, help="Use 1800 or more for scored evidence.")
    parser.add_argument("--output", type=Path, required=True, help="New directory for separate measurement artifacts.")
    arguments = parser.parse_args()
    if arguments.seconds < 1:
        parser.error("Expected a positive duration.")
    try:
        deployment = selected(arguments, ROOT)
        if deployment and (
            arguments.gateway_workers not in (None, deployment.workers)
            or arguments.blocking_workers not in (None, deployment.blocking_workers)
        ):
            raise ValueError("Worker flags conflict with the selected deployment.")
    except (ValueError, OSError) as error:
        parser.error(str(error))
    arguments.gateway_workers = deployment.workers if deployment else (arguments.gateway_workers or 1)
    arguments.blocking_workers = deployment.blocking_workers if deployment else (arguments.blocking_workers or 4)
    output = arguments.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    clients = cases_for_clients()
    domains = tuple(case.domain for case in clients[0])
    run = {**capture(ROOT, "HEAD"), "workload_sha256": workload_hash(clients),
           "soak_sources_sha256": {name: sha256(Path(__file__).with_name(name))
                                   for name in ("load.py", "load_cases.py", "load_provider.py")},
           "invoke_arguments": ["--profile", arguments.profile, "--seconds", str(arguments.seconds),
                                "--gateway-workers", str(arguments.gateway_workers),
                                "--blocking-workers", str(arguments.blocking_workers)]}
    if deployment:
        run["deployment"] = deployment.evidence()
        run["soak_sources_sha256"]["deployment.py"] = sha256(Path(__file__).with_name("deployment.py"))
    write_json(output / "environment.json", run)
    started = utc()
    candidate_options = {"deployment": deployment} if deployment else {}
    with TemporaryDirectory(prefix="kavach-soak-") as directory, \
            provider(arguments.profile, clients) as local, fixture_provider() as external, \
            candidate(Path(directory), arguments.profile, local, external, arguments.gateway_workers,
                      arguments.blocking_workers, **candidate_options) as (url, key, ledger, pid):
        worker_log = Path(directory) / "gateway.log"
        original_workers = server_pids(worker_log)
        write_json(output / "progress.json", {
            "state": "warming_up", "started_utc": started, "gateway_pid": pid, "server_worker_pids": original_workers,
        })
        try:
            result = asyncio.run(run_soak(url, key, ledger, local, external, clients, arguments.seconds,
                                          arguments.profile, output, domains))
        except (AssertionError, RuntimeError) as error:
            write_json(output / "progress.json", {"state": "failed", "started_utc": started, "reason": str(error)})
            raise
        result["source_sha256"] = run["gateway_source_sha256"]
        result["source_unchanged"] = source_hash(ROOT) == run["gateway_source_sha256"]
        if not result["source_unchanged"]:
            result["latency_eligible"] = False
            result["unexpected_outcomes"]["candidate_source_changed"] += 1
        result["gateway_workers"] = arguments.gateway_workers
        result["blocking_workers_per_process"] = arguments.blocking_workers
        if deployment:
            result["deployment"] = deployment.evidence()
        result["server_worker_pids"] = original_workers
        result["server_workers_unchanged"] = (server_pids(worker_log) == original_workers
                                              and all(Path(f"/proc/{worker}").is_dir() for worker in original_workers))
        if not result["server_workers_unchanged"]:
            result["latency_eligible"] = False
            result["unexpected_outcomes"]["gateway_worker_replaced"] += 1
        result["workload_sha256"] = run["workload_sha256"]
        write_json(output / "report.json", result)
        write_json(output / "progress.json", {"state": "complete", "completed_utc": result["completed_utc"],
                                             "unexpected_outcomes": result["unexpected_outcomes"]})
        print(json.dumps(result, indent=2))
        if result["unexpected_outcomes"] or result["simulated_external_attempts"]:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
