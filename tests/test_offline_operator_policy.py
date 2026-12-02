"""Exercise policy and storage key custody through actual loopback entry points."""

import json
import secrets
import subprocess
import sys

import httpx
import pytest

from evaluation.harness import create_keys, gateway
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.errors import GatewayError
from kavach_prerouter.keywrap import open_storage_key
from kavach_prerouter.security import Scope, issue_token


def private(path, content):
    path.write_bytes(content)
    path.chmod(0o600)
    return path


def test_policy_alias_redaction_and_tool_denial(tmp_path):
    rules = private(tmp_path / "policy.json", json.dumps({
        "schema_version": 1, "field_aliases": {"case_contact": "employee_name"},
        "allowed_tools": ["lookup"], "action": "redact",
    }).encode())
    with fixture_provider() as provider, gateway(
        tmp_path, provider, extra_env={"KAVACH_STRUCTURAL_POLICY_FILE": str(rules)},
    ) as (url, key, _), httpx.Client(base_url=url, trust_env=False) as api:
        auth = {"Authorization": "Bearer " + issue_token(key, Scope("tenant", "matter", "session"))}
        body = {"model": "kavach-echo", "messages": [{"role": "user", "content":
                '{"case_contact":"सिरानी वेमिरा","days":6}'}]}
        def submit(tool):
            return api.post("/v1/chat/completions", headers=auth, json={**body, "tools": [tool]})
        blocked = submit({"type": "function", "function": {"name": "not_allowed"}})
        assert blocked.status_code == 403
        assert submit({"type": "mcp", "server_url": "https://fixture.invalid"}).status_code == 403
        assert not provider.requests
        allowed = submit({"type": "function", "function": {"name": "lookup"}})
        assert allowed.status_code == 200, allowed.text
        wire = json.loads(provider.requests[-1]["body"])
        sent = json.loads(wire["messages"][0]["content"])
        assert sent == {"case_contact": "[REDACTED]", "days": 6}
        assert "सिरानी" not in allowed.text
        assert "[REDACTED]" in allowed.text
        assert "KAVACH_" not in json.dumps(wire)


def test_customer_wrapping_key_reopens_the_same_vault(tmp_path):
    create_keys(tmp_path)
    original = tmp_path / "storage.key"
    custodian = private(tmp_path / "custodian.key", secrets.token_hex(32).encode())
    wrapped = tmp_path / "wrapped.key"
    with fixture_provider() as provider, gateway(tmp_path, provider) as (url, key, _), httpx.Client(
        base_url=url, trust_env=False,
    ) as api:
        auth = {"Authorization": "Bearer " + issue_token(key, Scope("tenant", "matter", "session"))}
        def send(client):
            return client.post("/v1/chat/completions", headers=auth, json={"model": "kavach-echo", "messages": [
                {"role": "user", "content": "Contact: custody-fixture@example.invalid."},
            ]})
        assert send(api).is_success
        first = json.loads(provider.requests[-1]["body"])["messages"][0]["content"]
    subprocess.run([sys.executable, "-m", "kavach_prerouter.operator", "wrap-storage-key",
                    "--storage-key", str(original), "--wrapping-key", str(custodian), "--output", str(wrapped)],
                   check=True, capture_output=True)
    assert original.read_bytes().strip() not in wrapped.read_bytes()
    wrong = private(tmp_path / "wrong.key", secrets.token_hex(32).encode())
    with pytest.raises(GatewayError, match="invalid_storage_key_envelope"):
        open_storage_key(wrapped, wrong)
    settings = {"KAVACH_STORAGE_KEY_FILE": str(wrapped), "KAVACH_STORAGE_KEY_WRAPPING_FILE": str(custodian)}
    with fixture_provider() as provider, gateway(tmp_path, provider, extra_env=settings) as (url, _, _), httpx.Client(
        base_url=url, trust_env=False,
    ) as api:
        reply = send(api)
        assert reply.is_success and "custody-fixture@example.invalid" in reply.text
        assert json.loads(provider.requests[-1]["body"])["messages"][0]["content"] == first


def test_aliases_keep_a_stable_synthetic_name_without_a_restore_mapping(tmp_path):
    from kavach_prerouter.security import Vault

    vault = Vault(tmp_path / "aliases.sqlite", secrets.token_bytes(32))
    scope = Scope("tenant", "matter", "session")
    raw = "Name: Ananya Rao. Email: aliases@example.invalid. Due in 3 days."
    result = vault.mask(scope, raw, action="aliases")
    assert "Ananya Rao" not in result and "aliases@example.invalid" not in result
    assert "Name: [REDACTED]" not in result and "Email: [REDACTED]" in result
    assert "Due in 3 days." in result and "<KAVACH_" not in result
    assert vault.mask(scope, raw, action="aliases") == result
    assert vault.restore(scope, result) == result and vault.verify() == 0
