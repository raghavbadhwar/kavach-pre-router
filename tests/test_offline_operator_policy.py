"""Exercise policy and storage key custody through actual loopback entry points."""

import json
import secrets
import subprocess
import sys

import httpx
import pytest

from evaluation.harness import create_keys, gateway
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter import protection, protocol, structural_packs
from kavach_prerouter.errors import GatewayError
from kavach_prerouter.field_policy import FieldPolicy, preview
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


def test_policy_preview_counts_the_same_spans_sent_on_wire(tmp_path):
    rules = private(tmp_path / "rules.json", b'{"schema_version":1}')
    content = 'Email: no-relay@example.invalid. Employee name: "युवंती मोरिल". Due in 6 days.'
    body = {"model": "kavach-echo", "messages": [{"role": "user", "content": content}]}
    fixture = tmp_path / "request.json"
    fixture.write_text(json.dumps(body), encoding="utf-8")
    command = [sys.executable, "-m", "kavach_prerouter.field_policy", "--policy", str(rules),
               "--synthetic-request", str(fixture)]
    completed = subprocess.run(command, check=True, capture_output=True, text=True)
    report = json.loads(completed.stdout)
    assert report["protected_values"] == report["protected_spans"] == 2
    assert report["file_references_unverified"] == 0
    assert "example.invalid" not in completed.stdout + completed.stderr
    assert "युवंती" not in completed.stdout + completed.stderr

    with fixture_provider() as provider, gateway(tmp_path, provider) as (url, key, _), httpx.Client(
        base_url=url, trust_env=False,
    ) as api:
        auth = {"Authorization": "Bearer " + issue_token(key, Scope("tenant", "matter", "session"))}
        response = api.post(protocol.CHAT, headers=auth, json=body)
        assert response.is_success
        assert response.json()["choices"][0]["message"]["content"] == content
        sent = json.loads(provider.requests[-1]["body"])["messages"][0]["content"]
        assert len(protection.TOKEN.findall(sent)) == report["protected_spans"]
        assert "example.invalid" not in sent and "युवंती" not in sent
        assert "Due in 6 days" in sent

    body["messages"][0]["content"] = "QRY-TULIP could be a patient ID. Keep it out of external dispatch."
    fixture.write_text(json.dumps(body), encoding="utf-8")
    held = subprocess.run(command, capture_output=True, text=True)
    assert held.returncode == 1 and "unverified_protected_value" in held.stderr
    assert "QRY-TULIP" not in held.stdout + held.stderr


def test_analysis_reuses_repeated_text_for_preview(monkeypatch):
    pattern_calls, declaration_calls = [], []
    detect = protection.detect_patterns_only
    discover = structural_packs.required_values

    def patterns(text):
        pattern_calls.append(text)
        return detect(text)

    def declarations(text):
        declaration_calls.append(text)
        return discover(text)

    monkeypatch.setattr(protection, "detect_patterns_only", patterns)
    monkeypatch.setattr(structural_packs, "required_values", declarations)
    message = "Email: reuse@example.invalid."
    report = preview(protocol.EMBEDDINGS, {"model": "kavach-echo", "input": [message] * 24}, FieldPolicy.load(None))
    assert report == {"protected_values": 1, "protected_spans": 1, "file_references_unverified": 0}
    assert pattern_calls.count(message) == declaration_calls.count(message) == 1


def test_policy_preview_validates_shape_and_reports_unverified_file_handles():
    policy = FieldPolicy.load(None)
    body = {"model": "kavach-echo", "input": [{"role": "user", "content": [
        {"type": "input_file", "file_id": "file-missing"},
    ]}]}
    assert preview(protocol.RESPONSES, body, policy)["file_references_unverified"] == 1
    body["input"][0]["content"][0]["file_id"] = "file id with spaces"
    with pytest.raises(GatewayError, match="invalid_request"):
        preview(protocol.RESPONSES, body, policy)


def test_preexisting_operator_alias_can_overlap_new_builtin(tmp_path):
    rules = private(tmp_path / "policy.json", json.dumps({
        "schema_version": 1, "field_aliases": {"health_plan_member_id": "patient_id"},
    }).encode())
    policy = FieldPolicy.load(rules)
    assert policy.field("health-plan-member-id") == "patient_id"
    assert FieldPolicy.load(None).field("health-plan-member-id") == "member_id"


def test_plain_content_holds_an_escaped_declared_value_before_dispatch(tmp_path):
    name = "युवंती मोरिल"
    content = json.dumps({"employee_name": name, "days": 6}, ensure_ascii=True)
    body = {"model": "kavach-echo", "messages": [{"role": "user", "content": content}]}
    with pytest.raises(GatewayError, match="unverified_protected_value"):
        preview(protocol.CHAT, body, FieldPolicy.load(None))
    with fixture_provider() as provider, gateway(tmp_path, provider) as (url, key, _), httpx.Client(
        base_url=url, trust_env=False,
    ) as api:
        auth = {"Authorization": "Bearer " + issue_token(key, Scope("tenant", "matter", "session"))}
        response = api.post(protocol.CHAT, headers=auth, json=body)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "unverified_protected_value"
        assert not provider.requests
