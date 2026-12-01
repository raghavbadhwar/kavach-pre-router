"""Qualified credentials, recovery controls, and exact provider dispatch."""
import asyncio
from dataclasses import replace
import json

import httpx
import pytest

from kavach_prerouter.errors import GatewayError
from kavach_prerouter.security import (
    Revocations, Scope, Sender, Vault, assert_claim_active, authenticate, issue_token,
    require_capability,
)

SIGNING_KEY = bytes(range(32))
STORAGE_KEY = bytes(reversed(SIGNING_KEY))
NEW_STORAGE_KEY = b"\xbd" * 32
RAW = "contacts@example.invalid"


def signed_scope(ledger, capability, *, actor="reviewer", domain="banking", task="triage"):
    return issue_token(
        SIGNING_KEY,
        Scope("tenant", "matter", "conversation", domain=domain, task=task, actor=actor,
              capabilities=frozenset({capability})),
        revocations=ledger,
    )


def resolve(ledger, token):
    return authenticate(SIGNING_KEY, "Bearer " + token, ledger)


def test_qualification_requires_signed_task_and_explicit_permission(tmp_path):
    ledger = Revocations.initialize(tmp_path / "revocations.sqlite")
    token = signed_scope(ledger, "submit", actor="submitter")
    scope = resolve(ledger, token)
    assert scope.actor == "submitter"
    assert scope.jti and scope.realm == ledger.realm and scope.exp
    require_capability(scope, "submit", domain="banking", task="triage")
    for capability, domain, task in [
        ("review", "banking", "triage"),
        ("submit", "legal", "triage"),
        ("submit", "banking", "decision"),
    ]:
        with pytest.raises(GatewayError):
            require_capability(scope, capability, domain=domain, task=task)
    with pytest.raises(GatewayError):
        authenticate(SIGNING_KEY, "Bearer " + token)
    with pytest.raises(GatewayError):
        issue_token(SIGNING_KEY, replace(scope, capabilities=frozenset({"submit", "review"})),
                    revocations=ledger)


def test_active_revocation_invalidates_previously_authenticated_scope(tmp_path):
    path = tmp_path / "revocations.sqlite"
    ledger = Revocations.initialize(path)
    submit = resolve(ledger, signed_scope(ledger, "submit"))
    review_token = signed_scope(ledger, "review")
    review = resolve(ledger, review_token)
    assert_claim_active(submit, review.jti, review.exp)
    ledger.revoke(review.jti)

    for reopened in (ledger, Revocations(path)):
        with pytest.raises(GatewayError, match="credential_revoked"):
            resolve(reopened, review_token)
    with pytest.raises(GatewayError, match="credential_revoked"):
        require_capability(review, "review")
    with pytest.raises(GatewayError, match="credential_revoked"):
        assert_claim_active(submit, review.jti, review.exp)
    require_capability(submit, "submit")


def test_missing_corrupt_or_recreated_ledger_fails_closed(tmp_path):
    path = tmp_path / "revocations.sqlite"
    ledger = Revocations.initialize(path)
    token = signed_scope(ledger, "review")
    scope = resolve(ledger, token)
    original_realm = ledger.realm
    path.unlink()
    with pytest.raises(GatewayError):
        Revocations(path)
    assert not path.exists()
    with pytest.raises(GatewayError):
        require_capability(scope, "review")
    path.write_bytes(b"not sqlite")
    path.chmod(0o600)
    with pytest.raises(GatewayError):
        Revocations(path)
    path.unlink()
    replacement = Revocations.initialize(path)
    assert replacement.realm != original_realm
    with pytest.raises(GatewayError):
        resolve(replacement, token)
    with pytest.raises(GatewayError):
        require_capability(scope, "review")


def test_qualified_originals_require_reveal_and_match_the_task(tmp_path):
    ledger = Revocations.initialize(tmp_path / "revocations.sqlite")
    vault = Vault(tmp_path / "vault.db", STORAGE_KEY, revocations=ledger)
    submit = resolve(ledger, signed_scope(ledger, "submit", actor="submitter"))
    reveal = resolve(ledger, signed_scope(ledger, "reveal"))
    other = resolve(ledger, signed_scope(ledger, "reveal", task="other"))
    protected = vault.mask(submit, RAW)
    target = {"task": "triage", "policy": "pinned", "destination": "local"}
    record = {"upstream_id": "file_provider_001", "original": RAW, "qualification": target}
    file_id = vault.put_file(submit, record, protected_text=protected)
    assert vault.get_file_reference(submit, file_id, renew_tokens=False, qualification=target) == "file_provider_001"
    assert vault.restore(reveal, protected) == RAW
    assert vault.get_file(reveal, file_id) == record
    for unauthorized in (submit, other):
        with pytest.raises(GatewayError):
            vault.restore(unauthorized, protected)
        with pytest.raises(GatewayError):
            vault.get_file(unauthorized, file_id)
    for expected in (None, {**target, "policy": "different"}):
        with pytest.raises(GatewayError):
            vault.get_file_reference(submit, file_id, qualification=expected)


def test_sender_transmits_only_the_approved_exact_bytes(tmp_path):
    ledger = Revocations.initialize(tmp_path / "revocations.sqlite")
    scope = resolve(ledger, signed_scope(ledger, "submit"))
    captures = []
    payload = b'{ "model" : "demo", "value": 1.00 }'

    async def provider(request):
        captures.append((request.url, request.headers["content-type"], await request.aread()))
        return httpx.Response(200, json={"ok": True})

    async def run():
        sender = Sender("http://127.0.0.1:9000")
        assert sender.destination("local") == "http://127.0.0.1:9000"
        await sender._client.aclose()
        sender._client = httpx.AsyncClient(transport=httpx.MockTransport(provider))
        try:
            await sender.request(scope, "POST", "/v1/chat/completions",
                                 content=payload, content_type="application/json")
            with pytest.raises(GatewayError):
                await sender.request(scope, "POST", "/v1/chat/completions",
                                     content=payload, content_type="application/json", json=json.loads(payload))
            ledger.revoke(scope.jti)
            with pytest.raises(GatewayError, match="credential_revoked"):
                await sender.request(scope, "POST", "/v1/chat/completions",
                                     content=payload, content_type="application/json")
        finally:
            await sender.aclose()

    asyncio.run(run())
    assert captures == [(httpx.URL("http://127.0.0.1:9000/v1/chat/completions"), "application/json", payload)]
