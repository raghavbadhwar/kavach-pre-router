"""Qualified credentials, recovery controls, and exact provider dispatch."""
import asyncio
from dataclasses import replace
import json

import httpx
import pytest

from kavach_prerouter.errors import GatewayError
from kavach_prerouter.security import (
    Revocations, Scope, Sender, Vault, assert_claim_active, authenticate, issue_token,
    require_capability, reserve_review_dispatch,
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


def test_spent_approval_is_shared_by_scope_and_survives_ledger_reopen(tmp_path):
    path = tmp_path / "revocations.sqlite"
    ledger = Revocations.initialize(path)
    scope = resolve(ledger, signed_scope(ledger, "submit"))
    reserve_review_dispatch(scope, "approval-1")
    reopened = Revocations(path)
    second_scope = resolve(reopened, signed_scope(reopened, "submit", actor="another-actor"))
    with pytest.raises(GatewayError, match="approval_spent"):
        reserve_review_dispatch(second_scope, "approval-1")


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


def test_rotation_reencrypts_entries_and_invalidates_open_old_key(tmp_path):
    import sqlite3

    ledger = Revocations.initialize(tmp_path / "revocations.sqlite")
    database = tmp_path / "vault.db"
    vault = Vault(database, STORAGE_KEY, revocations=ledger)
    scope = resolve(ledger, signed_scope(ledger, "reveal"))
    token = vault.mask(scope, RAW)
    record = {"name": "Fictional tender", "original": RAW}
    identifier = vault.put_file(scope, record, protected_text=token)
    old_connection = Vault(database, STORAGE_KEY, revocations=ledger)

    def ciphertext():
        with sqlite3.connect(database) as connection:
            return connection.execute("SELECT ciphertext FROM entries ORDER BY kind").fetchall()

    before = ciphertext()
    review_key = vault.review_key()
    assert vault.rotate_key(NEW_STORAGE_KEY) == 2
    after = ciphertext()
    assert all(left != right for left, right in zip(before, after, strict=True))
    reopened = Vault(database, NEW_STORAGE_KEY, revocations=ledger)
    assert reopened.mask(scope, RAW) == token
    assert reopened.restore(scope, token) == RAW
    assert reopened.get_file(scope, identifier) == record
    assert reopened.review_key() == review_key
    with pytest.raises(GatewayError):
        Vault(database, STORAGE_KEY, revocations=ledger)
    with pytest.raises(GatewayError):
        old_connection.restore(scope, token)
    assert reopened.verify() == 2


def test_vault_migrates_legacy_storage_and_rejects_replacement_ledger(tmp_path):
    import sqlite3

    database = tmp_path / "legacy.db"
    old_scope = Scope("tenant", "matter", "session")
    original = Vault(database, STORAGE_KEY)
    token = original.mask(old_scope, RAW)
    # Legacy storage used the same derived encryption and lookup keys directly
    # and had no vault_material header.
    with sqlite3.connect(database) as connection:
        connection.execute("DROP TABLE IF EXISTS vault_material")
    ledger = Revocations.initialize(tmp_path / "revocations.sqlite")
    migrated = Vault(database, STORAGE_KEY, revocations=ledger)
    assert migrated.restore(old_scope, token) == RAW
    recreated = Revocations.initialize(tmp_path / "new-ledger.sqlite")
    with pytest.raises(GatewayError):
        Vault(database, STORAGE_KEY, revocations=recreated)
    with pytest.raises(GatewayError):
        Vault(database, STORAGE_KEY)
