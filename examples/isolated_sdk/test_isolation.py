"""Exercise the actual Linux isolation boundary, SDK and synthetic loopback provider."""

import os
from pathlib import Path
import subprocess
import sys

import pytest

from tests.test_assist_sdk import EMAIL, assist, credential, wire_token

pytestmark = pytest.mark.skipif(not Path("/usr/bin/bwrap").exists(), reason="requires Linux bubblewrap")


def launch(tmp_path, url, token, source):
    script = tmp_path / "client.py"
    script.write_text(source)
    auth = tmp_path / "agent.token"
    auth.write_text(token)
    auth.chmod(0o600)
    return subprocess.run([sys.executable, "-m", "examples.isolated_sdk", "--token-file", auth,
                           "--port", url.rsplit(":", 1)[1], script], input=EMAIL, text=True,
                          env={**os.environ, "OPENROUTER_API_KEY": "fake"}, capture_output=True, timeout=45)


def test_only_private_listener_and_masked_assistant(tmp_path):
    with assist(tmp_path) as (url, key, ledger, provider):
        token = credential(key, ledger)
        source = '''
import errno
import os
from pathlib import Path
import socket
import sys
import httpx
from openai import OpenAI

assert not Path(TOKEN_PATH).exists()
assert socket.if_nameindex() == [(1, "lo")]
assert "OPENROUTER_API_KEY" not in os.environ
assert len(os.environ["OPENAI_API_KEY"]) == 64
for family, address in ((socket.AF_INET, "192.0.2.1"), (socket.AF_INET6, "2001:db8::1")):
    with socket.socket(family) as probe:
        probe.settimeout(1)
        assert probe.connect_ex((address, 443)) == errno.ENETUNREACH
with httpx.Client(base_url=os.environ["OPENAI_BASE_URL"]) as request:
    assert request.get("/models").status_code == 403
    request.headers["Authorization"] = "Bearer " + os.environ["OPENAI_API_KEY"]
    assert request.get("/models?target=other").status_code == 403
    assert request.post("/files", json={}).status_code == 403
    assert request.post("/responses", json={"model":"kavach-private","stream":True}).status_code == 400
    assert request.post("/responses", json={"input":"a"*140000}).status_code == 413
text = sys.stdin.read()
model = os.environ["OPENAI_MODEL"]
with OpenAI(max_retries=0) as client:
    assert client.models.list().data[0].id == model
    print(client.responses.create(model=model, input=text).output_text)
    print(client.chat.completions.create(model=model, messages=[{"role":"user","content":text}]).choices[0].message.content)
'''
        result = launch(tmp_path, url, token, source.replace("TOKEN_PATH", repr(str(tmp_path / "agent.token"))))
        assert result.returncode == 0, result.stderr
        assert len(provider.requests) == 2
        assert result.stdout.count(wire_token(provider)) == 2
        assert token not in result.stdout + result.stderr and EMAIL not in result.stdout + result.stderr


def test_human_credential_does_not_launch(tmp_path):
    with assist(tmp_path) as (url, key, ledger, provider):
        result = launch(tmp_path, url, credential(key, ledger, reveal=True), "print('executed')")
        assert result.returncode != 0 and not result.stdout and not provider.requests
