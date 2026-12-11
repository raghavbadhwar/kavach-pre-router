import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from evaluation.harness import service, unused_port
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.protection import TOKEN

ROOT = Path(__file__).resolve().parents[1]
SETUP = ROOT / "setup-kavach.sh"


def payload(path):
    segment = path.read_text().strip().split(".")[1]
    segment += "=" * (-len(segment) % 4)
    return json.loads(base64.urlsafe_b64decode(segment))


def setup(tmp_path, *args):
    env = os.environ.copy()
    env["KAVACH_VENV"] = str(Path(sys.executable).parent.parent)
    return subprocess.run(
        ["bash", str(SETUP), "--data-dir", str(tmp_path), "--no-install", *args],
        cwd="/", env=env, text=True, capture_output=True, check=True,
    )


def test_private_repeatable_setup_rotates_short_lived_scoped_tokens(tmp_path):
    result = setup(tmp_path)
    human, agent = tmp_path / "human.token", tmp_path / "agent.token"
    first_human, first_agent = payload(human), payload(agent)
    signing_key = (tmp_path / "signing-key").read_bytes()
    storage_key = (tmp_path / "storage-key").read_bytes()

    assert "token" not in result.stdout.lower()
    assert (tmp_path / "policy.json").read_text() == (
        '{"schema_version":1,"local_model":"kavach-local","applications":["personal"]}\n'
    )
    assert (tmp_path / "kavach").stat().st_mode & 0o777 == 0o700
    for name in ("signing-key", "storage-key", "human.token", "agent.token", "policy.json"):
        assert (tmp_path / name).stat().st_mode & 0o777 == 0o600
    for claims, actor, capabilities in (
        (first_human, "human", ["reveal", "submit"]),
        (first_agent, "agent", ["submit"]),
    ):
        assert claims["tenant"] == "local"
        assert claims["matter"] == claims["session"] == "default"
        assert claims["domain"] == "privacy" and claims["task"] == "assist"
        assert claims["application"] == "personal" and claims["sub"] == actor
        assert sorted(claims["capabilities"]) == capabilities
        assert claims["policy"] == "ONPREM_ONLY"
        assert int(time.time()) < claims["exp"] <= int(time.time()) + 900

    setup(tmp_path)
    assert (tmp_path / "signing-key").read_bytes() == signing_key
    assert (tmp_path / "storage-key").read_bytes() == storage_key
    second_human, second_agent = payload(human), payload(agent)
    assert second_human["jti"] != first_human["jti"]
    assert second_agent["jti"] != first_agent["jti"]


def test_cloud_policy_requires_explicit_switch_and_policy_file_is_preserved(tmp_path):
    setup(tmp_path, "--cloud")
    assert payload(tmp_path / "human.token")["policy"] == "CLOUD_ALLOWED"
    policy = tmp_path / "policy.json"
    policy.write_text('{"schema_version":1,"local_model":"operator-choice","applications":["personal"]}\n')
    setup(tmp_path)
    assert policy.read_text().startswith('{"schema_version":1,"local_model":"operator-choice"')
    assert payload(tmp_path / "agent.token")["policy"] == "ONPREM_ONLY"


def test_launcher_starts_loopback_service_from_another_working_directory(tmp_path):
    setup(tmp_path)
    env = os.environ.copy()
    env["KAVACH_VENV"] = str(Path(sys.executable).parent.parent)
    port = unused_port()
    url = f"http://127.0.0.1:{port}"
    launcher = str(tmp_path / "kavach")
    prompt = "Contact avery.fixture@example.invalid"
    with fixture_provider() as provider:
        env["KAVACH_LOCAL_URL"] = provider.url
        with service([launcher, "serve", "--port", str(port)], Path("/"), env, url,
                     "/readyz", tmp_path / "gateway.log"):
            def invoke(command, stdin):
                return subprocess.run(
                    [launcher, command, "--gateway", url], input=stdin, cwd="/", env=env,
                    text=True, capture_output=True, check=True, timeout=30,
                ).stdout.strip()

            assert invoke("ask", prompt) == prompt
            call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                    "params": {"name": "kavach_ask", "arguments": {"prompt": prompt}}}
            result = json.loads(invoke("mcp", json.dumps(call) + "\n"))
            assert TOKEN.search(result["result"]["content"][0]["text"])
            assert len(provider.requests) == 2
            assert all(b"avery.fixture" not in request["body"] for request in provider.requests)
    assert "avery.fixture" not in (tmp_path / "gateway.log").read_text()
