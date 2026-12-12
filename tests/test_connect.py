"""Run the actual SDK as a child against the real local assistant."""
import json
from pathlib import Path
import os
import subprocess
import sys

import pytest

from kavach_prerouter.connect import environment
from kavach_prerouter.errors import GatewayError
from kavach_prerouter.security import _unb64
from tests.test_agent_setup import run_setup
from tests.test_assist_sdk import EMAIL, assist, credential, wire_token


def test_connect_uses_local_gateway_and_masked_agent_answer(tmp_path, monkeypatch):
    assert run_setup(tmp_path).returncode == 0
    root = tmp_path / "data"
    monkeypatch.setenv("KAVACH_VENV", str(Path(sys.executable).parent.parent))
    with assist(tmp_path) as (url, key, ledger, provider):
        token = credential(key, ledger)
        (root / "agent.token").write_text(token)
        monkeypatch.setenv("OPENAI_BASE_URL", "http://127.0.0.1:1/v1")
        monkeypatch.setenv("OPENAI_API_KEY", "example")
        monkeypatch.setenv("OPENROUTER_API_KEY", "example")
        monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
        command = [root / "kavach", "connect", "--gateway", url, "--", sys.executable, "-c", """
import os, sys
from openai import OpenAI
assert "HTTP_PROXY" not in os.environ and "OPENROUTER_API_KEY" not in os.environ
with OpenAI(max_retries=0) as client:
    response = client.responses.create(model=os.environ['OPENAI_MODEL'], input=sys.stdin.read())
    assert response.kavach_verification['state'] == 'masked'
    print(response.output_text)
"""]
        result = subprocess.run(command, input=EMAIL, text=True, capture_output=True, timeout=30)
        assert result.returncode == 0, result.stderr
        assert wire_token(provider) in result.stdout
        assert EMAIL not in result.stdout and token not in result.stdout + result.stderr
        assert os.environ["OPENAI_API_KEY"] == "example"
        ledger.revoke(json.loads(_unb64(token.split(".")[1]))["jti"])
        expired = subprocess.run(command, input=EMAIL, text=True, capture_output=True, timeout=30)
        assert expired.returncode == 1 and "connection failed" in expired.stderr
        assert token not in expired.stderr and len(provider.requests) == 1


def test_connect_rejects_reveal_credential_and_unsafe_file(tmp_path):
    with assist(tmp_path) as (url, key, ledger, provider):
        path = tmp_path / "agent.token"
        path.write_text(credential(key, ledger, reveal=True))
        path.chmod(0o600)
        with pytest.raises(ValueError):
            environment(url, path)
        path.write_text(credential(key, ledger))
        path.chmod(0o644)
        with pytest.raises(ValueError):
            environment(url, path)
        assert not provider.requests


@pytest.mark.parametrize("url", ["https://example.invalid", "http://127.0.0.1:3916/other"])
def test_connect_rejects_remote_or_modified_origins(tmp_path, url):
    with pytest.raises(GatewayError):
        environment(url, tmp_path / "unused")
