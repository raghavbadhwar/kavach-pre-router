"""Exercise local document processing and named Codex approval over loopback."""

import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from evaluation.harness import create_keys, gateway
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter import codex_summary
from kavach_prerouter.app import create_app
from kavach_prerouter.errors import GatewayError
from kavach_prerouter.revocations import Revocations
from kavach_prerouter.security import Scope, authenticate, issue_token


DOCUMENT = "/internal/v1/document-summary"
REVIEWS = "/internal/v1/reviews/"
PRIVATE = "forest-canary@example.invalid"
FILENAME = "private-customer-name.txt"
FACTS = {"currency": "INR", "proposed_payment": 1200}
SOURCE = f"Proposed payment: INR 1200. Private note: {PRIVATE}."
MODEL = "gpt-6.1-terra"


def bearer(key, ledger, role, actor, *, policy="CLOUD_ALLOWED", tenant="tenant"):
    scope = Scope(tenant, "matter", "session", policy=policy, domain="banking",
                  task="payment-summary", actor=actor, capabilities=frozenset({role}))
    return {"Authorization": "Bearer " + issue_token(key, scope, revocations=ledger)}


def document(api, auth, *, cloud=False, source=SOURCE, filename=FILENAME, mime="text/plain"):
    return api.post(DOCUMENT + ("/codex" if cloud else ""), headers=auth,
                    files={"file": (filename, source, mime)}, data={"purpose": "user_data"})


def test_local_document_path_works_without_any_model_or_cloud_credential(tmp_path):
    ledger = Revocations.initialize(tmp_path / "revocations.sqlite")
    with fixture_provider() as provider, gateway(tmp_path, provider, extra_env={
        "KAVACH_PROFILE": "high-assurance", "KAVACH_REVOCATION_DB": str(ledger.path),
    }) as (url, key, _), httpx.Client(base_url=url, trust_env=False) as api:
        submit = bearer(key, ledger, "submit", "alice", policy="ONPREM_ONLY")
        recognized = document(api, submit)
        assert recognized.status_code == 200, recognized.text
        assert recognized.json() == {
            "answer": FACTS, "kavach_verification": {"task": "payment-summary", "state": "local_only"},
        }
        table = document(api, submit, source="currency,proposed_payment\nINR,1200\n",
                         filename="private.csv", mime="text/csv")
        assert table.json() == recognized.json()
        ambiguous = document(api, submit, source="Proposed payment may be INR 1200 or 1900.")
        assert ambiguous.status_code == 422
        assert ambiguous.json()["error"]["code"] == "document_summary_held"
        assert document(api, submit, cloud=True).status_code == 404
        assert document(api, submit, source=b"\xff").status_code == 422
        path, token = tmp_path / FILENAME, tmp_path / "submit.token"
        path.write_text(SOURCE)
        token.write_text(submit["Authorization"].split()[1])
        token.chmod(0o600)
        invoked = subprocess.run([
            sys.executable, "-m", "kavach_prerouter", "--gateway", url, "--token-file", str(token),
            "--submit-document", str(path),
        ], capture_output=True, text=True, timeout=15, check=True)
        assert json.loads(invoked.stdout) == recognized.json()
        assert not provider.requests


@pytest.fixture
def bubblewrap():
    if not Path(codex_summary.BWRAP).is_file() or subprocess.run([
        codex_summary.BWRAP, "--unshare-all", "--ro-bind", "/", "/", "/usr/bin/true",
    ], capture_output=True, timeout=5).returncode:
        pytest.skip("This environment cannot run a Bubblewrap namespace.")


def test_cloud_document_sends_only_immutable_approved_json_once(tmp_path, bubblewrap, monkeypatch):
    ledger = Revocations.initialize(tmp_path / "revocations.sqlite")
    fixture = tmp_path / "codex"
    fixture.write_text("""#!/usr/bin/python3
import json
import os
import pathlib
import sys
import urllib.request

prompt = sys.stdin.buffer.read()
assert os.getcwd() == "/work"
assert not pathlib.Path("/workspace").exists()
assert not pathlib.Path("/etc/codex").exists()
assert "KAVACH_STORAGE_KEY_FILE" not in os.environ
assert "HTTP_PROXY" not in os.environ
assert "gpt-6.1-terra" in sys.argv
assert "--ignore-user-config" in sys.argv
assert "features.shell_tool=false" in sys.argv
assert "features.unified_exec=false" in sys.argv
assert b"forest-canary" not in prompt and b"private-customer-name" not in prompt
assert not pathlib.Path("/codex-home/auth.json").exists()
option = next(arg for arg in sys.argv if arg.startswith("model_providers.kavach.base_url="))
url = json.loads(option.split("=", 1)[1]) + "/responses"
body = {
    "model": "gpt-6.1-terra",
    "input": [{"role": "user", "content": [{"type": "input_text", "text": prompt.decode()}]}],
}
secret = os.environ["KAVACH_CODEX_SESSION"]
changed = dict(body, input=[{"role": "user", "content": [{"type": "input_text", "text": "unapproved"}]}])
for payload, code in ((changed, 422), (body, 200), (body, 409)):
    request = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                     headers={"Authorization": "Bearer " + secret})
    try:
        with urllib.request.urlopen(request, timeout=4) as response:
            assert response.status == code
            response.read()
    except urllib.error.HTTPError as error:
        assert error.code == code and code != 200
pathlib.Path(sys.argv[sys.argv.index("--output-last-message") + 1]).write_text(
    '{"currency":"INR","proposed_payment":999,"private":"generated-canary"}'
)
""")
    fixture.chmod(0o700)
    auth_file = tmp_path / "auth.json"
    auth_file.write_text('{"auth_mode":"apikey","OPENAI_API_KEY":"sk-fictional-test-key"}')
    auth_file.chmod(0o600)
    key = create_keys(tmp_path)
    settings = {
        "KAVACH_PROFILE": "high-assurance", "KAVACH_REVOCATION_DB": str(ledger.path),
        "KAVACH_GATEWAY_SIGNING_KEY_FILE": str(tmp_path / "signing.key"),
        "KAVACH_STORAGE_KEY_FILE": str(tmp_path / "storage.key"), "KAVACH_DB": str(tmp_path / "vault.db"),
        "KAVACH_CODEX_MODEL": MODEL, "KAVACH_CODEX_EXECUTABLE": str(fixture),
        "KAVACH_CODEX_AUTH_FILE": str(auth_file),
    }
    for setting, value in settings.items():
        monkeypatch.setenv(setting, value)
    with fixture_provider() as provider:
        monkeypatch.setitem(codex_summary._BASE_URLS, "apikey", provider.url + "/v1")
        provider.forced_text = json.dumps(FACTS)
        with TestClient(create_app()) as api:
            exercise_review(api, key, ledger, provider)
            verify_changed_login_does_not_send(api, key, ledger, provider.requests, auth_file)


def exercise_review(api, key, ledger, provider):
    wire = provider.requests
    submit = bearer(key, ledger, "submit", "alice")
    review = bearer(key, ledger, "review", "bob")
    local = bearer(key, ledger, "submit", "alice", policy="ONPREM_ONLY")
    assert document(api, local, cloud=True).status_code == 403
    held = document(api, submit, cloud=True)
    assert held.status_code == 202, held.text
    assert held.json()["state"] == "held" and not wire
    base = REVIEWS + held.json()["review_id"]
    outsider = bearer(key, ledger, "review", "bob", tenant="other")
    assert api.get(base, headers=outsider).status_code == 404
    assert api.put(base, headers=review, json={"version": 1, "text": "Proposed payment: INR 9999."}).status_code == 409
    assert api.post(base + "/codex-dispatch", headers=submit, json={
        "version": 1, "sha256": "0" * 64,
    }).status_code == 409
    staged = api.post(base + "/prepare", headers=review, json={"version": 1})
    assert staged.status_code == 200, staged.text
    detail = staged.json()
    inspected = api.get(base, headers=review).json()
    assert detail == inspected
    assert detail["destination"].startswith(provider.url + "/v1/responses#")
    assert detail["model"] == MODEL
    approved_bytes = base64.b64decode(detail["bytes_b64"], validate=True)
    assert hashlib.sha256(approved_bytes).hexdigest() == detail["sha256"]
    body = json.loads(approved_bytes)
    assert json.loads(body["input"][0]["content"][0]["text"])["facts"] == FACTS
    assert all(value.encode() not in approved_bytes for value in (FILENAME, PRIVATE, "Private note"))
    confirmation = {field: detail[field] for field in ("version", "sha256")}
    same_actor = bearer(key, ledger, "review", "alice")
    assert api.post(base + "/approve", headers=same_actor, json=confirmation).status_code == 403
    assert api.post(base + "/approve", headers=review, json={**confirmation, "sha256": "0" * 64}).status_code == 409
    assert api.post(base + "/approve", headers=review, json=confirmation).status_code == 200
    assert api.post(base + "/dispatch", headers=submit, json=confirmation).status_code == 409
    assert not wire

    def dispatch():
        return api.post(base + "/codex-dispatch", headers=submit, json=confirmation)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [call.result() for call in [pool.submit(dispatch), pool.submit(dispatch)]]
    assert sorted(reply.status_code for reply in results) == [200, 409], [reply.text for reply in results]
    result = next(reply for reply in results if reply.is_success)
    assert result.json() == {
        "answer": FACTS, "kavach_verification": {"task": "payment-summary", "state": "locally_corrected"},
    }
    assert [request["body"] for request in wire] == [approved_bytes]


def verify_changed_login_does_not_send(api, key, ledger, wire, auth_file):
    submit = bearer(key, ledger, "submit", "alice")
    review = bearer(key, ledger, "review", "bob")
    held = document(api, submit, cloud=True)
    base = REVIEWS + held.json()["review_id"]
    staged = api.post(base + "/prepare", headers=review, json={"version": 1}).json()
    confirmation = {field: staged[field] for field in ("version", "sha256")}
    assert api.post(base + "/approve", headers=review, json=confirmation).status_code == 200
    auth_file.write_text('{"auth_mode":"apikey","OPENAI_API_KEY":"replacement-fixture-key"}')
    response = api.post(base + "/codex-dispatch", headers=submit, json=confirmation)
    assert response.status_code == 409 and response.json()["error"]["code"] == "codex_configuration_changed"
    assert len(wire) == 1


@pytest.mark.parametrize("mode", ("apikey", "chatgpt"))
def test_installed_codex_writes_approved_prompt_on_loopback(tmp_path, monkeypatch, bubblewrap, mode):
    """Opt in with an installed native CLI. The endpoint and login are fictional."""
    executable = os.getenv("KAVACH_TEST_CODEX_EXECUTABLE")
    if not executable:
        pytest.skip("Set KAVACH_TEST_CODEX_EXECUTABLE to run the native Codex integration.")
    auth = tmp_path / "codex-auth.json"
    credentials = {"auth_mode": mode}
    if mode == "apikey":
        credentials["OPENAI_API_KEY"] = "sk-kavach-synthetic-fixture"
    else:
        credentials.update(last_refresh=datetime.now(timezone.utc).isoformat(), tokens={
            "id_token": "eyJhbGciOiJub25lIn0.e30.synthetic", "access_token": "fictional-access-token",
            "refresh_token": "fictional-refresh-token", "account_id": "fictional-account",
        })
    auth.write_text(json.dumps(credentials))
    auth.chmod(0o600)
    ledger = Revocations.initialize(tmp_path / "revocations.sqlite")
    key = b"h" * 32
    scope = authenticate(key, bearer(key, ledger, "submit", "alice")["Authorization"], ledger)
    approved = codex_summary.proposal_wire(scope, {
        "model": MODEL, "projection": FACTS, "task_id": "fictional-handle",
    })
    with fixture_provider() as provider:
        provider.forced_text = json.dumps(FACTS)
        monkeypatch.setitem(codex_summary._BASE_URLS, mode, provider.url + "/v1")
        bridge = codex_summary.CodexSummary(MODEL, Path(executable).resolve(strict=True), auth)
        assert bridge.run(scope, approved, FACTS) == {
            "answer": FACTS, "kavach_verification": {"task": "payment-summary", "state": "model_confirmed"},
        }
        assert len(provider.requests) == 1
        request = provider.requests[0]
        assert request["method"] == "POST" and request["path"] == "/v1/responses"
        assert request["body"] == approved.content
        assert not any(value in request["body"] for value in (
            str(Path.cwd()).encode(), str(tmp_path).encode(), PRIVATE.encode(), FILENAME.encode(),
            b"<environment_context>",
        ))
        if mode == "apikey":
            with fixture_provider() as foreign:
                provider.redirect = foreign.url + "/v1/responses"
                with pytest.raises(GatewayError, match="codex_summary_failed"):
                    bridge.run(scope, approved, FACTS)
                assert not foreign.requests
                assert len(provider.requests) == 2
