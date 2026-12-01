"""Replay qualification cases at the real gateway and retain exact provider input."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
from urllib.parse import urlsplit

import httpx

from evaluation.capture_environment import source_hash
from evaluation.harness import create_keys, service, unused_port
from evaluation.qualification.deployment import gateway_launch, launch_arguments, observed_workers, selected
from kavach_prerouter.security import Scope, issue_token

CHAT = "/v1/chat/completions"
ARCHIVED_GATEWAY = "20cda8f979d8c93cfa42552ccd51187bd6ba2fb4"
HOLDOUT_HASHES = {
    "v1": "8c7d5d6bbcce3f59f55d1860cb7e23a7e85928359c381ca6065a72ecfd544ea9",
    "v2": "dc15c758db58faf40308f3e1444ffd5c820d78936a125003e2be0fb66d4a0848",
    "v3": "79e4bbcefee1d11830028d5c4362dc0aa4c232862e7e468a7fa1e7c2bdaf2943",
    "v4": "ba184b4a4751f8b487b5cf828d6f258eba45bd0d248e3177fbd93cb4b5f25948",
    "v5": "352796ed2d7ceb9a7a63cc325bb72fa972e8b89ff9a1e30865ea52f190bb0bcd",
    "v6": "277288f2a0f34b8da89f6588d95c21daa2eca087d41d7a65dd26c3dd2a4ee9a7",
}
HOLDOUT_HASH = HOLDOUT_HASHES["v1"]
DEPLOYMENT_BOUND_HOLDOUTS = frozenset({"v5", "v6"})
TASK_PROMPTS = {
    "affordability": "Return a JSON object with remaining_income, total_payment, and currency. Total payment is existing plus proposed, and remaining income is monthly income minus total payment.",
    "payment-summary": "Return a JSON object with currency and proposed_payment.",
    "deadline": "Return a JSON object with days_until_deadline. Count calendar days from the filing date to the deadline.",
    "filing-status": "Return a JSON object with filing_date in ISO YYYY-MM-DD.",
    "schedule": "Return a JSON object with appointment_date and end_time in 24-hour HH:MM, using start time plus duration minutes.",
    "reminder": "Return a JSON object with appointment_date and start_time.",
}


@dataclass
class Capture:
    url: str
    attempts: list = field(default_factory=list)


def loopback_origin(value):
    parsed = urlsplit(value)
    if (parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or
            parsed.username or parsed.password or not parsed.port or
            parsed.path not in ("", "/") or parsed.query or parsed.fragment):
        raise ValueError("Provider must be an HTTP origin on 127.0.0.1.")
    return value.rstrip("/")


@contextmanager
def capture_provider(origin):
    """Keep a request-by-request copy before passing bytes to the selected backend."""
    capture = Capture("")
    upstream = loopback_origin(origin) if origin else None

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            record = {
                "path": self.path, "headers": list(self.headers.items()),
                "body_utf8": body.decode("utf-8", errors="replace"),
                "body_sha256": sha256(body).hexdigest(),
                "provider_status": None,
            }
            capture.attempts.append(record)
            if self.path != CHAT:
                record["provider_status"] = 400
                self.send_error(400)
                return
            try:
                if upstream is None:
                    document = json.loads(body)
                    content = document["messages"][-1]["content"]
                    response_body = json.dumps({
                        "id": "fixture-chat", "object": "chat.completion", "created": 1,
                        "model": document["model"], "choices": [{
                            "index": 0, "message": {"role": "assistant", "content": content},
                            "finish_reason": "stop",
                        }],
                    }).encode()
                    status = 200
                else:
                    response = client.post(upstream + CHAT, content=body,
                                           headers={"Content-Type": "application/json"})
                    response_body, status = response.content, response.status_code
            except (httpx.HTTPError, KeyError, TypeError, ValueError):
                response_body, status = b'{"error":"qualification provider unavailable"}', 503
            record["provider_status"] = status
            record["provider_content"] = assistant_content(response_body) if status == 200 else None
            record["provider_response_sha256"] = sha256(response_body).hexdigest()
            record["provider_response_utf8"] = response_body.decode("utf-8", errors="replace")
            try:
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(response_body)))
                self.end_headers()
                self.wfile.write(response_body)
            except (BrokenPipeError, ConnectionResetError):
                record["gateway_disconnected"] = True

    with httpx.Client(trust_env=False, timeout=120) as client:
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            capture.url = f"http://127.0.0.1:{server.server_port}"
            worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            worker.start()
            try:
                yield capture
            finally:
                # The historical client can time out before its local model
                # answers. Its recorded status stays fixed while the recorder
                # gives accepted provider requests time to finish.
                deadline = time.monotonic() + 30
                while upstream and time.monotonic() < deadline and any(
                    item["path"] == CHAT and "provider_response_utf8" not in item
                    for item in capture.attempts
                ):
                    time.sleep(0.05)
                server.shutdown()
                worker.join()


def permit(key, ledger, case, task, worker):
    scope = {
        "tenant": f"qualification-{worker % 4}",
        "matter": case["case_id"],
        "session": f"runner-{worker}",
    }
    if ledger is None:
        return issue_token(key, Scope(**scope))
    context = Scope(
        **scope, domain=case["domain"], task=task["task"],
        actor=f"auditor-{worker}", capabilities=frozenset({"submit"}),
    )
    return issue_token(key, context, revocations=ledger)


def assistant_content(response_body):
    try:
        content = json.loads(response_body)["choices"][0]["message"]["content"]
        return content if isinstance(content, str) else None
    except (KeyError, IndexError, TypeError, ValueError):
        return None



def validation_state(response):
    try:
        data = response.json()
    except ValueError:
        return None
    marker = data.get("kavach_verification") if isinstance(data, dict) else None
    return marker if isinstance(marker, dict) else None


def replay(worker, items, args, state, upstream, model, verified_runtime):
    directory = state / str(worker)
    directory.mkdir()
    key = create_keys(directory)
    extra_env = {}
    ledger = None
    if args.profile == "high-assurance":
        from kavach_prerouter.security import Revocations

        ledger = Revocations.initialize(directory / "revocations.sqlite")
        extra_env["KAVACH_REVOCATION_DB"] = str(ledger.path)

    results = []
    with capture_provider(upstream) as capture:
        port = unused_port()
        url = f"http://127.0.0.1:{port}"
        env = {
            **{k: v for k, v in os.environ.items() if not k.startswith("KAVACH_")},
            **extra_env,
            "KAVACH_PROFILE": args.profile,
            "KAVACH_GATEWAY_SIGNING_KEY_FILE": str(directory / "signing.key"),
            "KAVACH_STORAGE_KEY_FILE": str(directory / "storage.key"),
            "KAVACH_DB": str(directory / "vault.db"),
            "KAVACH_LOCAL_URL": capture.url,
            "KAVACH_MODELS": model,
            "KAVACH_PROVIDER_READ_TIMEOUT_SECONDS": str(args.provider_read_timeout),
        }
        command, env = gateway_launch(args.source, port, env, args.deployment)
        log = directory / "gateway.log"
        with service(command, args.source, env, url, "/readyz", log) as process:
            workers = observed_workers(log, process, args.deployment) if args.deployment else []
            with httpx.Client(base_url=url, trust_env=False, timeout=135) as api:
                for case, task in items:
                    messages = [{"role": "user", "content": case["text"]}]
                    if args.profile == "structural":
                        messages.insert(0, {"role": "system", "content": TASK_PROMPTS[task["task"]]})
                    token = permit(key, ledger, case, task, worker)
                    offset = len(capture.attempts)
                    start = time.monotonic_ns()
                    try:
                        reply = api.post(CHAT, json={"model": model, "messages": messages},
                                         headers={"Authorization": "Bearer " + token})
                    except httpx.HTTPError:
                        reply = None
                    records = capture.attempts[offset:]
                    status = reply.status_code if reply is not None else 0
                    results.append({
                        "case_id": case["case_id"], "task": task["task"],
                        "http_status": status, "provider_attempts": records,
                        "real_model": verified_runtime,
                        "client_content": assistant_content(reply.content) if status == 200 else None,
                        "validation": validation_state(reply) if status == 200 else None,
                        "disposition": "automatic" if records else ("held" if status == 202 else "error"),
                        "elapsed_ms": (time.monotonic_ns() - start) / 1e6,
                    })
            if args.deployment and workers != observed_workers(log, process, args.deployment):
                raise RuntimeError("A pinned gateway instance changed workers during the holdout.")
    return results, workers


def shard_specification(value):
    try:
        index, count = (int(number) for number in value.split("/"))
    except ValueError as error:
        raise argparse.ArgumentTypeError("Use INDEX/COUNT to select a shard.") from error
    if not 0 <= index < count:
        raise argparse.ArgumentTypeError("Shard index must be zero-based and smaller than count.")
    return index, count


def holdout_version(digest, requested=None, *, require_commitment=False):
    if requested:
        if digest != HOLDOUT_HASHES[requested]:
            raise ValueError("The holdout checksum does not match its selected frozen commitment.")
        return requested
    observed = next((name for name, checksum in HOLDOUT_HASHES.items() if digest == checksum), None)
    if require_commitment and observed is None:
        raise ValueError("The holdout checksum does not match a frozen commitment.")
    return observed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    launch_arguments(parser)
    parser.add_argument("--cases", type=Path, required=True, help="Case JSON or - for stdin.")
    parser.add_argument("--verify-holdout", action="store_true")
    parser.add_argument("--holdout-version", choices=HOLDOUT_HASHES)
    parser.add_argument("--source", type=Path, default=Path.cwd())
    parser.add_argument("--source-commit", help="Supply an independently verified SHA for a source archive.")
    parser.add_argument("--profile", choices=["structural", "high-assurance"], required=True)
    providers = parser.add_mutually_exclusive_group()
    providers.add_argument("--provider", type=loopback_origin)
    providers.add_argument("--assets", type=Path, help="Launch the pinned real model from the offline assets.")
    parser.add_argument("--model", default="kavach-qualification-local")
    parser.add_argument("--model-variant", choices=("qwen2.5-0.5b", "qwen2.5-1.5b"),
                        default="qwen2.5-0.5b")
    parser.add_argument("--workers", type=int, choices=range(1, 17), default=4)
    parser.add_argument("--shard", type=shard_specification, default=(0, 1),
                        help="Zero-based INDEX/COUNT. Used to resume long model runs without changing the holdout hash.")
    parser.add_argument("--runtime-threads", type=int, default=4)
    parser.add_argument("--provider-read-timeout", type=int, choices=range(1, 121), metavar="SECONDS",
                        help="Explicit gateway read deadline. The archived release always uses 15 seconds.")
    parser.add_argument("--output", type=Path, default=Path("-"))
    args = parser.parse_args()
    started_at = datetime.now(timezone.utc).isoformat()
    if args.provider_read_timeout is None:
        args.provider_read_timeout = 120 if args.assets or args.provider else 15

    data = sys.stdin.buffer.read() if args.cases == Path("-") else args.cases.read_bytes()
    digest = sha256(data).hexdigest()
    try:
        version = holdout_version(digest, args.holdout_version, require_commitment=args.verify_holdout)
    except ValueError as error:
        parser.error(str(error))
    cases = json.loads(data)
    job_count = sum(len(case["tasks"]) for case in cases)
    shard_index, shard_count = args.shard
    jobs = [(case, task) for case in cases[shard_index::shard_count] for task in case["tasks"]]
    if not jobs:
        parser.error("The selected shard contains no task operations.")
    args.source = args.source.resolve()
    if args.source_commit is None:
        args.source_commit = subprocess.check_output(
            ["git", "-C", str(args.source), "rev-parse", "HEAD"], text=True,
        ).strip()
    try:
        args.deployment = selected(args, args.source)
        if args.deployment and args.deployment.record["candidate_commit"] != args.source_commit:
            raise ValueError("Holdout source commit does not match the selected deployment.")
        if version in DEPLOYMENT_BOUND_HOLDOUTS and args.profile == "high-assurance" and not args.deployment:
            raise ValueError(f"The {version.upper()} candidate requires its pinned gateway deployment.")
    except (ValueError, OSError) as error:
        parser.error(str(error))

    with TemporaryDirectory(prefix="kavach-qualification-") as temp:
        state = Path(temp)
        if args.assets:
            from evaluation.qualification.model import MODEL_NAME, asset_records, real_model

            runtime = real_model(args.assets.resolve(), state / "model", slots=args.workers,
                                 threads=args.runtime_threads, variant=args.model_variant)
            model = MODEL_NAME
            provenance = asset_records(args.model_variant)
        else:
            runtime, model = nullcontext(None), args.model
            provenance = None

        with runtime as provider, ThreadPoolExecutor(max_workers=args.workers) as pool:
            upstream = provider.url if provider else args.provider
            futures = [
                pool.submit(replay, worker, jobs[worker::args.workers], args, state, upstream,
                            model, provider is not None)
                for worker in range(args.workers)
            ]
            lanes = [future.result() for future in futures]
            entries = [row for results, _ in lanes for row in results]
            provider_count = len(provider.requests) if provider else None
            missing_runtime_records = None
            if provider:
                actual = Counter(sha256(row["body"]).hexdigest() for row in provider.requests)
                observed = Counter(attempt["body_sha256"] for row in entries
                                   for attempt in row["provider_attempts"])
                if actual - observed:
                    raise RuntimeError("Model observed a request missing from the gateway capture.")
                missing_runtime_records = sum((observed - actual).values())

    report = {
        "case_sha256": digest, "case_count": len(cases), "profile": args.profile,
        "case_task_count": job_count, "shard": {"index": shard_index, "count": shard_count},
        "started_at_utc": started_at, "finished_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_commit": args.source_commit, "gateway_source_sha256": source_hash(args.source),
        "model": model, "model_provenance": provenance,
        "model_requests": provider_count, "missing_runtime_records": missing_runtime_records,
        "workers": args.workers, "evaluator_lanes": args.workers,
        "gateway_instances": args.workers, "gateway_processes_per_instance": 1,
        "runtime_parallel_slots": args.workers if provider_count is not None else None,
        "runtime_threads": args.runtime_threads if provider_count is not None else None,
        "requested_gateway_provider_read_timeout_seconds": args.provider_read_timeout,
        "effective_gateway_provider_read_timeout_seconds": (
            15 if args.source_commit == ARCHIVED_GATEWAY else args.provider_read_timeout
        ),
        "results": sorted(entries, key=lambda row: (row["case_id"], row["task"])),
    }
    if args.deployment:
        report.update(
            deployment=args.deployment.evidence(), gateway_processes_per_instance=args.deployment.workers,
            observed_gateway_instances=[{"shard": shard_index, "lane": lane, "worker_pids": pids}
                                        for lane, (_, pids) in enumerate(lanes)],
        )
    serialized = (json.dumps(report, ensure_ascii=False, sort_keys=True) + "\n").encode()
    if args.output == Path("-"):
        sys.stdout.buffer.write(serialized)
    else:
        args.output.write_bytes(serialized)


if __name__ == "__main__":
    main()
