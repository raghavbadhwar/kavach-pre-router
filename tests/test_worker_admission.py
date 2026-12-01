import contextlib
import json
import os
import re
import signal
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

from evaluation.harness import ROOT, create_keys, service, unused_port
from kavach_prerouter.revocations import Revocations
from kavach_prerouter.security import Scope, authenticate, issue_token


pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux Uvicorn workers and flock")


def wait_until(check, seconds=8):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        result = check()
        if result:
            return result
        time.sleep(0.02)
    raise AssertionError("Worker condition did not become true")


@contextlib.contextmanager
def blocked_provider():
    observed = []
    reply = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            observed.append(request)
            if not reply.wait(20):
                raise AssertionError("Provider reply was not released")
            facts = json.loads(request["messages"][-1]["content"])
            raw = json.dumps({
                "id": "chatcmpl-fixture", "created": 1700000000, "model": request["model"],
                "object": "chat.completion", "choices": [{"index": 0, "finish_reason": "stop",
                    "message": {"role": "assistant", "content": json.dumps(facts)}}],
            }).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            with contextlib.suppress(BrokenPipeError, ConnectionResetError):
                self.wfile.write(raw)

    class Server(ThreadingHTTPServer):
        request_queue_size = 32

    with Server(("127.0.0.1", 0), Handler) as server:
        serving = threading.Thread(target=server.serve_forever, daemon=True)
        serving.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", observed, reply
        finally:
            reply.set()
            server.shutdown()
            serving.join()


def worker_slot_counts(log):
    pids = {int(value) for value in re.findall(r"Started server process \[(\d+)\]", log.read_text())}
    counts = {}
    for pid in pids:
        count = 0
        try:
            for descriptor in Path(f"/proc/{pid}/fd").iterdir():
                with contextlib.suppress(FileNotFoundError, PermissionError):
                    node = Path(os.readlink(descriptor))
                    if node.name.startswith("slot-") and node.parent.name.startswith("kavach-admission-"):
                        count += 1
        except (FileNotFoundError, PermissionError):
            continue
        counts[pid] = count
    return counts


def test_workers_share_capacity_and_live_state_across_crash_and_restart(tmp_path):
    log = tmp_path / "gateway.log"
    key = create_keys(tmp_path)
    ledger = Revocations.initialize(tmp_path / "revocations.db")
    token = issue_token(key, Scope("tenant", "matter", "session", domain="banking", task="payment-summary",
                                  actor="fixture", capabilities=frozenset({"submit", "reveal"})), revocations=ledger)
    scope = authenticate(key, "Bearer " + token, ledger)
    other = issue_token(key, Scope("outside", "matter", "session", domain="banking", task="payment-summary",
                                  actor="outside", capabilities=frozenset({"submit", "reveal"})), revocations=ledger)
    note = "Proposed payment: INR 1200.\nReference: worker.fixture@example.invalid"
    body = {"model": "kavach-echo", "messages": [{"role": "user", "content": note}]}

    with blocked_provider() as (provider, observed, reply):
        port = unused_port()
        url = f"http://127.0.0.1:{port}"
        command = [sys.executable, "-m", "kavach_prerouter", "--port", str(port), "--workers", "2"]
        env = {
            **os.environ, "KAVACH_PROFILE": "high-assurance", "KAVACH_MODELS": "kavach-echo",
            "KAVACH_LOCAL_URL": provider, "KAVACH_PROVIDER_READ_TIMEOUT_SECONDS": "25",
            "KAVACH_MAX_IN_FLIGHT": "16", "KAVACH_BLOCKING_WORKERS": "4",
            "KAVACH_GATEWAY_SIGNING_KEY_FILE": str(tmp_path / "signing.key"),
            "KAVACH_STORAGE_KEY_FILE": str(tmp_path / "storage.key"),
            "KAVACH_REVOCATION_DB": str(ledger.path), "KAVACH_DB": str(tmp_path / "vault.db"),
        }

        def post(credential=token):
            return httpx.post(url + "/v1/chat/completions", json=body,
                              headers={"Authorization": f"Bearer {credential}"}, trust_env=False, timeout=25)

        with service(command, ROOT, env, url, "/readyz", log):
            wait_until(lambda: len(worker_slot_counts(log)) == 2)
            with ThreadPoolExecutor(max_workers=17) as clients:
                pending = [clients.submit(post) for _ in range(16)]
                try:
                    wait_until(lambda: len(observed) == 16)
                    counts = worker_slot_counts(log)
                    assert len(counts) == 2 and all(counts.values()) and sum(counts.values()) == 16
                    busy = post()
                    assert busy.status_code == 429 and busy.headers["Retry-After"] == "1"
                    assert busy.json()["error"]["code"] == "gateway_busy"
                    assert httpx.get(url + "/readyz", trust_env=False).status_code == 200
                    assert len(observed) == 16

                    killed = max(counts, key=counts.get)
                    os.kill(killed, signal.SIGKILL)
                    wait_until(lambda: any(p.done() for p in pending))
                    recovered = clients.submit(post)
                    wait_until(lambda: len(observed) == 17)
                finally:
                    reply.set()
                assert recovered.result().status_code == 200
                assert any(isinstance(p.exception(), httpx.HTTPError) for p in pending)
                assert sum(p.exception() is None and p.result().status_code == 200 for p in pending) == 16 - counts[killed]
                wait_until(lambda: any(pid not in counts for pid in worker_slot_counts(log)))
            ledger.revoke(scope.jti)
            for _ in range(4):
                assert post().status_code == 401
            outsider = post(other)
            assert outsider.status_code == 200
            assert observed[-1]["messages"][-1]["content"] != observed[0]["messages"][-1]["content"]

        assert all("worker.fixture@example.invalid" not in repr(item) for item in observed)
        same_scope = issue_token(
            key, Scope("tenant", "matter", "session", domain="banking", task="payment-summary", actor="fixture",
                       capabilities=frozenset({"submit", "reveal"})), revocations=ledger,
        )
        with service(command, ROOT, env, url, "/readyz", log):
            assert post().status_code == 401
            restored = post(same_scope)
            assert restored.status_code == 200
            assert "worker.fixture@example.invalid" in restored.json()["choices"][0]["message"]["content"]
            assert observed[-1] == observed[0]
