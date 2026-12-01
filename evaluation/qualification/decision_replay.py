"""Exercise a running loopback decision model through the actual Kavach workbench."""

import argparse
from contextlib import contextmanager
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
from urllib.parse import urlsplit

import httpx

from evaluation.demo import verify_file_8412
from evaluation.harness import gateway, service, unused_port
from evaluation.qualification.egress import network_scope
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.adviser import BACKENDS, QUESTIONS, valid_projection
from kavach_prerouter.security import Scope, issue_token


@contextmanager
def capture_adviser(backend, upstream):
    endpoint = urlsplit(upstream)
    if (
        endpoint.scheme != "http"
        or endpoint.hostname != "127.0.0.1"
        or endpoint.username
        or endpoint.password
        or endpoint.path not in ("", "/")
        or endpoint.query
        or endpoint.fragment
    ):
        raise ValueError("Provide a loopback HTTP model origin.")
    model, path, _ = BACKENDS[backend]
    captures = []
    control = {"mode": "actual"}
    with httpx.Client(
        base_url=upstream, trust_env=False, timeout=90, follow_redirects=False
    ) as client:

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                if self.path != path:
                    self.send_error(404)
                    return
                raw = self.rfile.read(int(self.headers["Content-Length"]))
                packet = json.loads(raw)
                if packet["model"] != model:
                    self.send_error(400)
                    return
                if backend == "local-decider":
                    state = packet["state"]
                    assert packet["questions"] == QUESTIONS
                else:
                    state = json.loads(packet["prompt"])
                assert valid_projection(state)
                started = monotonic()
                mode = control["mode"]
                observation = {
                    "mode": mode,
                    "path": path,
                    "request_utf8": raw.decode(),
                    "sha256": sha256(raw).hexdigest(),
                }
                captures.append(observation)
                if mode == "actual":
                    try:
                        reply = client.post(
                            path,
                            content=raw,
                            headers={"Content-Type": "application/json"},
                        )
                        status, data = reply.status_code, reply.content
                    except httpx.RequestError:
                        status, data = (
                            503,
                            b'{"error":"actual local model transport unavailable"}',
                        )
                elif mode == "outage":
                    status, data = 503, b'{"error":"test provider outage"}'
                elif mode == "conflicting_fixture":
                    if backend == "local-decider":
                        body = {
                            "answers": {
                                "disposition": {
                                    "type": "choice",
                                    "choice": "b",
                                    "probabilities": {"a": 0.01, "b": 0.98, "c": 0.01},
                                }
                            }
                        }
                    else:
                        body = {
                            "response": json.dumps(
                                {"recommendation": "PROCEED", "evidenceIds": ["E1"]}
                            )
                        }
                    status, data = 200, json.dumps(body).encode()
                else:
                    raise ValueError(mode)
                observation.update(
                    response_status=status,
                    response_utf8=data.decode(),
                    elapsed_ms=round((monotonic() - started) * 1000, 3),
                )
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                try:
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                yield f"http://127.0.0.1:{server.server_port}", control, captures
            finally:
                server.shutdown()
                worker.join()


def observed_response(captures, index):
    deadline = monotonic() + 95
    while len(captures) <= index or "response_status" not in captures[index]:
        if monotonic() >= deadline:
            raise RuntimeError(
                "The local model did not return an independently observed response."
            )
        sleep(0.05)
    return captures[index]


def projection(statuses):
    return {
        "evidence": [
            {"id": f"E{idx}", "status": status, "unit": "text"}
            for idx, status in enumerate(statuses, 1)
        ],
        "issueCount": sum(s in ("rejected", "exception") for s in statuses),
        "omitted": 0,
    }


CASES = (
    ("banking-exception", ["verified", "exception"], "HOLD"),
    ("banking-clear", ["verified", "computed"], "PROCEED"),
    ("legal-rejected", ["rejected", "verified"], "HOLD"),
    ("legal-clear", ["verified"], "PROCEED"),
    ("personal-conflict", ["computed", "exception"], "HOLD"),
    ("insufficient", [], "ABSTAIN"),
)


def run(workbench, node, backend, upstream, deadline_seconds=None, tender_only=False):
    network_scope()
    if deadline_seconds is not None and not 1 <= deadline_seconds <= 60:
        raise ValueError(
            "The optional local adviser deadline must be between one and 60 seconds."
        )
    gateway_limits = (
        {"KAVACH_PROVIDER_READ_TIMEOUT_SECONDS": str(deadline_seconds)}
        if deadline_seconds
        else {}
    )
    workbench_limits = (
        {"KAVACH_LOCAL_ADVISER_TIMEOUT_SECONDS": str(deadline_seconds)}
        if deadline_seconds
        else {}
    )
    result = {
        "synthetic_only": True,
        "local_backend": backend,
        "requested_local_deadline_seconds": deadline_seconds,
        "model": BACKENDS[backend][0],
        "workbench": {},
        "projection_cases": [],
    }
    with TemporaryDirectory() as directory:
        state = Path(directory)
        with (
            fixture_provider() as echo,
            fixture_provider() as external,
            capture_adviser(backend, upstream) as (origin, control, captures),
            gateway(
                state,
                echo,
                external,
                extra_env={
                    "KAVACH_DECIDER_URL": origin,
                    "KAVACH_OLLAMA_URL": origin,
                    **gateway_limits,
                },
            ) as (gateway_url, key, _),
        ):
            port = unused_port()
            url = f"http://127.0.0.1:{port}"
            env = {
                **os.environ,
                "NEXT_TELEMETRY_DISABLED": "1",
                "KAVACH_GATEWAY_URL": gateway_url,
                "KAVACH_GATEWAY_MODEL": "kavach-echo",
                "KAVACH_GATEWAY_SIGNING_KEY_FILE": str(state / "signing.key"),
                "KAVACH_ADVISER_MODE": backend,
                **workbench_limits,
            }
            cli = workbench / "node_modules/next/dist/bin/next"
            with (
                service(
                    [
                        str(node),
                        str(cli),
                        "start",
                        "--hostname",
                        "127.0.0.1",
                        "--port",
                        str(port),
                    ],
                    workbench,
                    env,
                    url,
                    "/",
                    state / "workbench.log",
                ),
                httpx.Client(base_url=url, timeout=60, trust_env=False) as client,
            ):
                for mode in ("actual", "conflicting_fixture", "outage"):
                    control["mode"] = mode
                    count = len(captures)
                    body, checks = verify_file_8412(client, "ONPREM_ONLY")
                    advisor = body["adviser"]
                    if mode == "conflicting_fixture":
                        assert (
                            advisor["state"] == "accepted"
                            and advisor["opinion"]["contradictsPolicy"]
                        )
                    elif mode == "outage":
                        assert advisor["state"] == "unavailable"
                    assert (
                        len(captures) == count + 1
                        and body["vaultProof"]["rawBytesSentExternal"] == 0
                    )
                    if mode == "actual":
                        assert (
                            observed_response(captures, count)["response_status"] == 200
                        )
                    result["workbench"][mode] = {
                        "adviser": advisor,
                        "disposition": body["decision"]["disposition"],
                        "allowed_rupees": checks["TENDER_ALLOWED"]["computed"],
                        "excess_rupees": checks["TENDER_EXCESS"]["computed"],
                        "citations": checks["TENDER_LIMIT"]["citations"],
                        "capture": count,
                    }
            control["mode"] = "actual"
            token = issue_token(
                key, Scope("synthetic-decision", "review", "one", adviser=True)
            )
            with httpx.Client(
                base_url=gateway_url, timeout=45, trust_env=False
            ) as client:
                for name, statuses, expected in () if tender_only else CASES:
                    count = len(captures)
                    reply = client.post(
                        "/internal/v1/advice",
                        headers={"Authorization": "Bearer " + token},
                        json={"backend": backend, **projection(statuses)},
                    )
                    reply.raise_for_status()
                    data = reply.json()
                    assert (
                        len(captures) == count + 1
                        and observed_response(captures, count)["response_status"] == 200
                    )
                    obtained = data.get("recommendation") or (
                        "ABSTAIN" if data["state"] == "abstained" else data["state"]
                    )
                    result["projection_cases"].append(
                        {
                            "case": name,
                            "expected": expected,
                            "obtained": obtained,
                            "match": obtained == expected,
                            "adviser": data,
                            "capture": count,
                        }
                    )
            assert not external.requests
            result.update(
                provider_captures=captures,
                simulated_external_calls=len(external.requests),
                correct_projection_cases=sum(
                    row["match"] for row in result["projection_cases"]
                ),
            )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", type=Path, required=True)
    parser.add_argument("--node", type=Path, required=True)
    parser.add_argument(
        "--backend", choices=["local-decider", "local-structured"], required=True
    )
    parser.add_argument("--origin", default=os.environ.get("KAVACH_FLASH_URL"))
    parser.add_argument("--local-deadline-seconds", type=int)
    parser.add_argument("--tender-only", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not args.origin:
        parser.error(
            "Supply --origin or KAVACH_FLASH_URL with the loopback model endpoint."
        )
    result = run(
        args.workbench.resolve(),
        args.node.resolve(),
        args.backend,
        args.origin,
        args.local_deadline_seconds,
        args.tender_only,
    )
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
