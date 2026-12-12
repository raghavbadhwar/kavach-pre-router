"""Offline provider contracts with real policy loading, review and dispatch."""

import base64
import hashlib
import json

from fastapi.testclient import TestClient
import httpx
import pytest

from evaluation.harness import create_keys
from kavach_prerouter.app import create_app
from kavach_prerouter.protection import TOKEN
from kavach_prerouter.revocations import Revocations
from kavach_prerouter.security import Scope, issue_token
from tests.test_assist_cloud import MODEL, SUBMIT

CONTACT = "avery@example.invalid"


@pytest.mark.parametrize("provider,model", [
    ("fixture-a", "lab-a/alpha"),
    ("fixture-b/region", "lab-b/beta:free"),
])
@pytest.mark.parametrize("reveal,status", [(True, 200), (False, 200), (False, 429)])
def test_reviewed_provider_matrix(tmp_path, monkeypatch, provider, model, reveal, status):
    key = create_keys(tmp_path)
    policy = tmp_path / "policy"
    policy.write_text(json.dumps({
        "schema_version": 1, "local_model": "echo", "applications": ["desk"],
        "cloud": {"applications": ["desk"], "model": model, "provider": provider,
                  "reviewed_text": True, "templates": []},
    }))
    policy.chmod(0o600)
    secret = tmp_path / "fixture.key"
    secret.write_text("fixture-key")
    secret.chmod(0o600)
    for name, filename in {
        "GATEWAY_SIGNING_KEY_FILE": "signing.key", "STORAGE_KEY_FILE": "storage.key",
        "DB": "vault.sqlite", "REVOCATION_DB": "ledger.sqlite",
        "ASSIST_POLICY_FILE": policy.name, "OPENROUTER_KEY_FILE": secret.name,
    }.items():
        monkeypatch.setenv("KAVACH_" + name, str(tmp_path / filename))
    monkeypatch.setenv("KAVACH_PROFILE", "high-assurance")
    monkeypatch.setenv("KAVACH_OPENROUTER_MODEL", model)
    monkeypatch.setenv("KAVACH_OPENROUTER_PROVIDER", provider)
    monkeypatch.delenv("KAVACH_ASSIST_NER_DIR", raising=False)
    calls = []

    async def capture(self, request):
        calls.append(request)
        if status != 200:
            return httpx.Response(status, json={"error": "private-provider-debug"})
        content = json.loads(request.content)["messages"][-1]["content"]
        message = {"role": "assistant", "content": content, "reasoning": "private-provider-debug"}
        return httpx.Response(200, json={"choices": [{"message": message, "finish_reason": "stop"}]})

    # Replace only the socket boundary. Keep the production HTTPX client's settings.
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", capture)
    ledger = Revocations.initialize(tmp_path / "ledger.sqlite")

    def auth(actor, *capabilities):
        scope = Scope("tenant", "matter", "session", policy="CLOUD_ALLOWED", domain="privacy",
                      task="assist", actor=actor, application="desk", capabilities=frozenset(capabilities))
        return {"Authorization": "Bearer " + issue_token(key, scope, revocations=ledger)}

    try:
        owner = auth("human", "submit", "reveal") if reveal else auth("agent", "submit")
        reviewer = auth("reviewer", "review")
        with TestClient(create_app()) as api:
            held = api.post(SUBMIT, headers=owner, json={"model": MODEL, "prompt": "Contact: " + CONTACT})
            assert held.status_code == 202
            path = "/internal/v1/reviews/" + held.json()["review_id"]
            preview = api.post(path + "/prepare", headers=reviewer, json={"version": 1}).raise_for_status().json()
            wire = base64.b64decode(preview["bytes_b64"], validate=True)
            assert preview["sha256"] == hashlib.sha256(wire).hexdigest()
            assert preview["model"] == model and preview["destination"].endswith(f" ({provider})")
            body = json.loads(wire)
            assert body["model"] == model and body["store"] is body["stream"] is False
            assert body["provider"] == {"only": [provider], "allow_fallbacks": False,
                                        "data_collection": "deny", "zdr": True}
            assert b"avery" not in wire and b"example.invalid" not in wire
            assert TOKEN.sub("X", body["messages"][-1]["content"]) == "Contact: X"
            approval = {"version": preview["version"], "sha256": preview["sha256"]}
            api.post(path + "/approve", headers=reviewer, json=approval).raise_for_status()
            assert not calls
            result = api.post(path + "/assist-dispatch", headers=owner, json=approval)
            assert "private-provider-debug" not in result.text
            assert api.post(path + "/assist-dispatch", headers=owner, json=approval).status_code == 409
            assert len(calls) == 1 and calls[0].content == wire
            assert str(calls[0].url) == "https://openrouter.ai/api/v1/chat/completions"
            assert calls[0].headers["authorization"] == "Bearer fixture-key"
            if status == 429:
                assert result.status_code == 502 and CONTACT not in result.text
                return
            assert result.status_code == 200
            reply = result.json()
            receipt = reply["kavach_verification"]["receipt"]
            assert receipt["destination"] == preview["destination"]
            assert receipt["request_sha256"] == preview["sha256"]
            expected = "Contact: " + CONTACT if reveal else body["messages"][-1]["content"]
            assert reply["choices"][0]["message"]["content"] == expected
            assert (CONTACT in result.text) is reveal
    finally:
        ledger.close()
