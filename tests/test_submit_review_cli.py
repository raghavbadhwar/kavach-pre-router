import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import sys
import threading


ROOT = Path(__file__).resolve().parents[1]
SETUP = ROOT / "setup-kavach.sh"


class Gateway(BaseHTTPRequestHandler):
    calls = []
    status = 200
    response = {}

    def do_POST(self):
        content_type = self.headers.get("Content-Type", "")
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        self.__class__.calls.append((self.path, self.headers.get("Authorization"), content_type, body))
        self.send_response(self.__class__.status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(self.__class__.response).encode())

    def do_GET(self):
        self.__class__.calls.append((self.path, self.headers.get("Authorization"), "", b""))
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"review_id":"opaque_review","version":1,"state":"held"}')

    def log_message(self, *_):
        pass


def launch_data(tmp_path):
    env = os.environ.copy()
    env["KAVACH_VENV"] = str(Path(sys.executable).parent.parent)
    subprocess.run(
        ["bash", str(SETUP), "--data-dir", str(tmp_path), "--no-install", "--external-local"],
        cwd="/", env=env, check=True, capture_output=True,
    )


def gateway():
    Gateway.calls = []
    Gateway.status = 200
    server = ThreadingHTTPServer(("127.0.0.1", 0), Gateway)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_port}"


def run_launcher(tmp_path, *args, input_text=None):
    env = os.environ.copy()
    env["KAVACH_VENV"] = str(Path(sys.executable).parent.parent)
    return subprocess.run(
        [str(tmp_path / "kavach"), *args], cwd="/", env=env, text=True,
        input=input_text, capture_output=True,
    )


def test_submit_stdin_returns_only_allowlisted_review_metadata(tmp_path):
    launch_data(tmp_path)
    server, origin = gateway()
    Gateway.response = {
        "review_id": "review_" + "a" * 32, "version": 3, "state": "held",
        "prompt": "PRIVATE INPUT", "source": "PRIVATE SOURCE", "provider_bytes": "PRIVATE",
    }
    Gateway.status = 202
    try:
        result = run_launcher(tmp_path, "submit", "--gateway", origin, input_text="PRIVATE INPUT")
    finally:
        server.shutdown()
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"review_id": "review_" + "a" * 32, "version": 3, "state": "held"}
    assert "PRIVATE" not in result.stdout
    path, auth, content_type, body = Gateway.calls[0]
    assert path == "/internal/v1/assist/reviews"
    assert auth == "Bearer " + (tmp_path / "human.token").read_text().strip()
    assert "application/json" in content_type
    assert json.loads(body) == {"model": "kavach-private", "prompt": "PRIVATE INPUT"}


def test_submit_file_is_multipart_and_gateway_errors_do_not_echo_payload(tmp_path):
    launch_data(tmp_path)
    source = tmp_path / "sensitive.txt"
    source.write_text("PRIVATE DOCUMENT")
    server, origin = gateway()
    Gateway.status = 422
    Gateway.response = {"detail": "PRIVATE DOCUMENT", "error": {"code": "privacy_review_required"}}
    try:
        result = run_launcher(tmp_path, "submit", "--gateway", origin, "--file", str(source), "check this")
    finally:
        server.shutdown()
    assert result.returncode == 1
    assert "PRIVATE DOCUMENT" not in result.stderr
    path, _, content_type, body = Gateway.calls[0]
    assert path == "/internal/v1/assist/reviews"
    assert content_type.startswith("multipart/form-data;")
    assert b'name="model"\r\n\r\nkavach-private' in body
    assert b'name="purpose"\r\n\r\nassistants' in body
    assert b'name="prompt"\r\n\r\ncheck this' in body
    assert b'filename="document.txt"' in body and b"PRIVATE DOCUMENT" in body


def test_review_explicit_token_and_assist_dispatch_use_expected_routes(tmp_path):
    launch_data(tmp_path)
    supplied = tmp_path / "review.token"
    supplied.write_text("reviewer-token\n")
    supplied.chmod(0o600)
    server, origin = gateway()
    Gateway.response = {"id": "chatcmpl-local", "object": "chat.completion", "choices": []}
    try:
        review = run_launcher(
            tmp_path, "review", "--gateway", origin, "--token-file", str(supplied),
            "opaque_review", "inspect",
        )
        dispatch = run_launcher(
            tmp_path, "dispatch", "opaque_review", "--gateway", origin,
            "--version", "2", "--sha256", "a" * 64,
        )
    finally:
        server.shutdown()
    assert review.returncode == 0, review.stderr
    assert dispatch.returncode == 0, dispatch.stderr
    assert Gateway.calls[0][0] == "/internal/v1/reviews/opaque_review"
    assert Gateway.calls[0][1] == "Bearer reviewer-token"
    assert Gateway.calls[1][0] == "/internal/v1/reviews/opaque_review/assist-dispatch"
    assert Gateway.calls[1][1] == "Bearer " + (tmp_path / "human.token").read_text().strip()
    assert json.loads(dispatch.stdout)["object"] == "chat.completion"
