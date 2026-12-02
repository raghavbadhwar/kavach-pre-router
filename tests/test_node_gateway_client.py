"""Verify the native Node client through a real loopback gateway and provider."""

import json
import os
import shutil
import subprocess

import pytest

from evaluation.harness import ROOT, gateway
from evaluation.synthetic_provider import fixture_provider

from kavach_prerouter.security import Scope, issue_token


NODE = shutil.which("node")
CLIENT = ROOT / "evaluation" / "node_gateway_client.mjs"
pytestmark = pytest.mark.skipif(NODE is None, reason="Node is unavailable")


def run(base, token_file, *, proxy=None):
    env = os.environ.copy()
    if proxy is not None:
        env.update(NODE_USE_ENV_PROXY="1", HTTP_PROXY=proxy, NO_PROXY="", http_proxy=proxy, no_proxy="")
    return subprocess.run(
        [NODE, str(CLIENT), "--base", base, "--token-file", str(token_file)],
        env=env, capture_output=True, text=True, check=False, timeout=20,
    )


def test_structural_chat_ignores_environment_proxy_and_restores_synthetic_fixture(tmp_path):
    with fixture_provider() as provider, fixture_provider() as proxy, gateway(tmp_path, provider) as (base, key, _):
        token = issue_token(key, Scope("node-fixture", "chat-smoke", "loopback"))
        token_file = tmp_path / "node.token"
        token_file.write_text(token + "\n")
        token_file.chmod(0o600)
        result = run(base + "/v1", token_file, proxy=proxy.url)
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout) == {"synthetic_fixture": "node-contact", "exact_authorized_echo": True}
        assert not proxy.requests
        assert len(provider.requests) == 1
        wire = provider.requests[0]["body"]
        assert b"node.contact@example.invalid" not in wire
        assert b"17 days" in wire
        assert token not in result.stdout and token not in result.stderr


def test_rejects_remote_destinations_public_token_files_and_redirects(tmp_path):
    token_file = tmp_path / "node.token"
    token_file.write_text("synthetic.token.fixture\n")
    token_file.chmod(0o644)
    with fixture_provider() as local, fixture_provider() as target:
        assert run(f"http://gateway.example.invalid@127.0.0.1:{local.url.rsplit(':', 1)[-1]}", token_file).returncode == 1
        assert run("http://192.0.2.1:8080", token_file).returncode == 1
        assert run(local.url, token_file).returncode == 1
        assert not local.requests
        token_file.chmod(0o600)
        local.redirect = target.url
        result = run(local.url, token_file)
        assert result.returncode == 1
        assert "HTTP 307" in result.stderr
        assert len(local.requests) == 1
        assert not target.requests
