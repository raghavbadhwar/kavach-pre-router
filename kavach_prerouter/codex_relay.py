"""One-use loopback receiver for the native Codex Responses request."""

from contextlib import contextmanager
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import secrets
from threading import Lock, Thread

import httpx

from .errors import GatewayError
from .security import assert_active


class CodexRelay:
    def __init__(self, url, headers, wire, scope, check_policy):
        self.url = url
        self.headers = headers
        self.wire = wire
        self.payload = json.loads(wire.content)
        self.prompt = self.payload["input"][0]["content"][0]["text"]
        self.scope = scope
        self.check_policy = check_policy
        self.key = secrets.token_urlsafe(32)
        self.lock = Lock()
        self.attempted = False
        self.accepted = False

    @contextmanager
    def listen(self):
        relay = self

        class Handler(BaseHTTPRequestHandler):
            timeout = 5

            def log_message(self, *_):
                pass

            def do_GET(self):
                self.send_error(404)

            def do_POST(self):
                try:
                    relay.post(self)
                except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError,
                        httpx.HTTPError, GatewayError):
                    # Close the stream if it already started. Keep upstream data out of errors.
                    self.close_connection = True

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
            thread.start()
            try:
                yield f"http://127.0.0.1:{server.server_port}"
            finally:
                server.shutdown()
                thread.join()

    def post(self, request):
        auth = request.headers.get("Authorization", "").encode("latin-1")
        if request.path != "/v1/responses" or not hmac.compare_digest(auth, ("Bearer " + self.key).encode()):
            request.send_error(403)
            return
        length = int(request.headers.get("Content-Length", "0"))
        if not 1 <= length <= 256 * 1024:
            request.send_error(413)
            return
        native = json.loads(request.rfile.read(length))
        messages = [item for item in native["input"] if item.get("role") == "user"]
        if (native.get("model") != self.payload["model"] or native.get("tools")
                or not messages or messages[-1].get("content") != [
                    {"type": "input_text", "text": self.prompt},
                ]):
            request.send_error(422)
            return
        with self.lock:
            if self.attempted:
                request.send_error(409)
                return
            self.attempted = True
        assert_active(self.scope)
        self.check_policy()
        with httpx.Client(follow_redirects=False, trust_env=False, timeout=httpx.Timeout(28, connect=5)) as client:
            with client.stream("POST", self.url, headers=self.headers, content=self.wire.content) as upstream:
                if upstream.status_code != 200 or not upstream.headers.get("content-type", "").startswith(
                    "text/event-stream"
                ):
                    request.send_error(502)
                    return
                self.accepted = True
                request.send_response(200)
                request.send_header("Content-Type", "text/event-stream")
                request.end_headers()
                total = 0
                for chunk in upstream.iter_bytes():
                    total += len(chunk)
                    if total > 1024 * 1024:
                        return
                    request.wfile.write(chunk)
