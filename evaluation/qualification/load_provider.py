"""Deterministic loopback target shared by both phases of the qualification soak."""

import json
import socket
import threading
from collections import Counter
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from evaluation.synthetic_provider import json_bytes

from .load_cases import MODEL, MODEL_PATH, STRUCTURAL, answer


class Capture:
    def __init__(self, profile, clients):
        self.url = ""
        self.profile = profile
        self.direct_inputs = {case.source: case.facts for cases in clients for case in cases}
        self.counts = Counter()
        self.calls = []
        self.phase = "unassigned"
        self.failure = False
        self.forced_text = None
        self.hold = None
        self._lock = threading.Lock()

    def switch(self, phase, *, failure=False, forced_text=None, hold=None):
        with self._lock:
            self.phase = phase
            self.failure = failure
            self.forced_text = forced_text
            self.hold = hold
            self.calls.clear()

    def record(self, path, raw):
        with self._lock:
            self.calls.append((path, raw))
            self.counts[self.phase] += 1
            return self.failure, self.forced_text, self.hold

    def complete(self, payload):
        source = payload["messages"][-1]["content"]
        if self.profile == STRUCTURAL:
            return source
        known = self.direct_inputs.get(source)
        facts = dict(known) if known is not None else json.loads(source)
        reference = facts.pop("reference", None)
        reply = answer(facts)
        if reference is not None:
            reply["reference"] = reference
        return json_bytes(reply).decode()


class Responder(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64


@contextmanager
def provider(profile, clients):
    capture = Capture(profile, clients)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def setup(self):
            super().setup()
            self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.connection.settimeout(30)

        def log_message(self, *_arguments):
            pass

        def send_json(self, value, status=200):
            body = json_bytes(value)
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            failure, forced_text, hold = capture.record(self.path, raw)
            if hold is not None and not hold.wait(timeout=20):
                self.send_json({"error": "capacity probe timed out"}, 503)
                return
            if failure:
                self.send_json({"error": "fictional failure detail failure.fixture@example.invalid"}, 503)
                return
            if self.path != MODEL_PATH:
                self.send_json({"error": "unexpected fixture route"}, 404)
                return
            try:
                content = capture.complete(json.loads(raw)) if forced_text is None else forced_text
            except (KeyError, TypeError, ValueError):
                self.send_json({"error": "invalid synthetic request"}, 422)
                return
            self.send_json({
                "id": "chatcmpl-load-fixture", "object": "chat.completion", "created": 1700000000, "model": MODEL,
                "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
            })

    with Responder(("127.0.0.1", 0), Handler) as server:
        capture.url = f"http://127.0.0.1:{server.server_port}"
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            yield capture
        finally:
            server.shutdown()
            thread.join()
