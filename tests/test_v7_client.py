"""CLI entry points must not initialize the gateway or model stack."""
import subprocess
import sys

import pytest


@pytest.mark.parametrize("name", ["client", "connect"])
def test_client_imports_are_lightweight(name):
    code = f"""
import sys
from kavach_prerouter import {name}
assert not {{'kavach_prerouter.security', 'kavach_prerouter.protection', 'onnxruntime', 'fastapi'}} & sys.modules.keys()
"""
    subprocess.run([sys.executable, "-c", code], check=True)


def test_plain_ask_uses_loopback_and_stdin(tmp_path, monkeypatch):
    import json
    from tests.test_privacy_client import Gateway, server

    httpd, token, gateway = server(tmp_path)
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("NO_PROXY", "")
    try:
        reply = subprocess.run([sys.executable, "-m", "kavach_prerouter.client", "ask",
                                "--gateway", gateway, "--token-file", str(token)],
                               text=True, input="Confirm ₹40.", capture_output=True, check=True)
        assert reply.stdout == "A plain answer.\n"
        path, headers, body = Gateway.received.pop()
        assert path == "/v1/chat/completions"
        assert headers["Authorization"] == "Bearer synthetic-token"
        assert json.loads(body)["messages"] == [{"role": "user", "content": "Confirm ₹40."}]
    finally:
        httpd.shutdown()
        httpd.server_close()


@pytest.mark.parametrize("url", ["http://example.invalid", "http://localhost", "http://127.0.0.1/path",
                                 "http://guest@127.0.0.1", "http://127.0.0.1?other"])
def test_plain_ask_checks_origin_before_opening_token(url):
    from kavach_prerouter.client import GatewayError, _ask_local

    with pytest.raises(GatewayError):
        _ask_local(url, None, "Hi", "local")


@pytest.mark.parametrize("status,body", [(307, b""), (200, b"invalid"), (200, b" " * 9),
                                          (403, b'{"error":{"code":"privacy_review_required"}}')],
                         ids=["redirect", "invalid", "over-limit", "needs-review"])
def test_plain_ask_rejects_invalid_response(tmp_path, monkeypatch, capsys, status, body):
    from kavach_prerouter import client
    from tests.test_privacy_client import Gateway, server

    def reply(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(status)
        if status == 307:
            self.send_header("Location", gateway)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    monkeypatch.setattr(Gateway, "do_POST", reply)
    if status == 200:
        monkeypatch.setattr(client, "_RESPONSE_LIMIT", 8)
    httpd, token, gateway = server(tmp_path)
    try:
        assert client.main(["ask", "--gateway", gateway, "--token-file", str(token), "Private"]) != 0
        capture = capsys.readouterr()
        assert not capture.out and "Private" not in capture.err
        assert ("local privacy review" in capture.err) == (status == 403)
    finally:
        httpd.shutdown()
        httpd.server_close()
