"""Qualified credentials, recovery controls, and exact provider dispatch."""
import asyncio
from dataclasses import replace
import json

import httpx
import pytest

from kavach_prerouter.errors import GatewayError
from kavach_prerouter.security import (
    Revocations, Scope, Sender, Vault, advance_review_version, assert_claim_active, assert_review_version,
    authenticate, issue_token,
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


def test_older_approved_version_cannot_dispatch_after_an_edit_and_ledger_reopen(tmp_path):
    path = tmp_path / "revocations.sqlite"
    ledger = Revocations.initialize(path)
    submit = resolve(ledger, signed_scope(ledger, "submit", actor="submitter"))
    review = resolve(ledger, signed_scope(ledger, "review"))
    identifier = "pending-review-1"
    saved_version = advance_review_version(review, identifier, 1)
    assert saved_version == 2
    assert_review_version(review, identifier, saved_version)
    edited_version = advance_review_version(review, identifier, saved_version)
    assert edited_version == 3

    fresh = Revocations(path)
    new_submit = resolve(fresh, signed_scope(fresh, "submit", actor="submitter"))
    new_review = resolve(fresh, signed_scope(fresh, "review"))
    with pytest.raises(GatewayError, match="approval_stale"):
        reserve_review_dispatch(new_submit, identifier, saved_version)
    with pytest.raises(GatewayError, match="approval_stale"):
        assert_review_version(new_review, identifier, saved_version)
    with pytest.raises(GatewayError, match="approval_stale"):
        reserve_review_dispatch(new_submit, identifier)
    assert advance_review_version(new_review, identifier, saved_version) == 4
    assert_review_version(new_review, identifier, 4)
    reserve_review_dispatch(new_submit, identifier, 4, reviewer_jti=new_review.jti,
                            reviewer_exp=new_review.exp)
    with pytest.raises(GatewayError, match="approval_spent"):
        reserve_review_dispatch(new_submit, identifier, 4)


def test_live_credential_revocation_is_checked_when_reserving_approval(tmp_path):
    path = tmp_path / "revocations.sqlite"
    ledger = Revocations.initialize(path)
    submit = resolve(ledger, signed_scope(ledger, "submit", actor="submitter"))
    reviewer = resolve(ledger, signed_scope(ledger, "review"))
    version = advance_review_version(reviewer, "approval-1", 1)
    ledger.revoke(reviewer.jti)
    with pytest.raises(GatewayError, match="credential_revoked"):
        reserve_review_dispatch(submit, "approval-1", version, reviewer_jti=reviewer.jti,
                                reviewer_exp=reviewer.exp)
    reserve_review_dispatch(submit, "approval-1", version)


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


def run_operator(*args, success=True):
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, "-m", "kavach_prerouter.operator", *map(str, args)],
        capture_output=True, check=False, text=True, timeout=20,
    )
    if success:
        assert result.returncode == 0, result.stderr
        assert not result.stderr
        return json.loads(result.stdout)
    assert result.returncode != 0
    return result.stderr


def test_recovery_operator_preserves_bindings_and_live_revocation(tmp_path):
    old_key = tmp_path / "old.key"
    current_key = tmp_path / "current.key"
    signing_key = tmp_path / "sign.key"
    ledger_path = tmp_path / "revocations.db"
    live = tmp_path / "live.db"
    backup = tmp_path / "backup.db"
    clean = tmp_path / "restored" / "vault.db"
    for path in (old_key, current_key, signing_key):
        run_operator("keygen", "--output", path)
        assert path.stat().st_mode & 0o777 == 0o600
    old = bytes.fromhex(old_key.read_text())
    current = bytes.fromhex(current_key.read_text())
    sign = bytes.fromhex(signing_key.read_text())
    run_operator("init-ledger", "--revocations", ledger_path)
    ledger = Revocations(ledger_path)
    args = ("--tenant", "tenant", "--matter", "matter", "--session", "session",
            "--domain", "banking", "--task", "triage", "--signing-key", signing_key,
            "--revocations", ledger_path)
    tokens = []
    for actor in ("before", "after"):
        token_file = tmp_path / (actor + ".token")
        issued = run_operator("issue", *args, "--actor", actor, "--capability", "reveal", "--output", token_file)
        token = token_file.read_text().strip()
        scope = authenticate(sign, "Bearer " + token, ledger)
        assert scope.jti == issued["credential_id"]
        tokens.append((scope, token))
    (revoked, revoked_token), (owner, _) = tokens

    vault = Vault(live, old, revocations=ledger)
    protected = vault.mask(owner, RAW)
    file_id = vault.put_file(owner, {"original": RAW}, protected_text=protected)
    reserve_review_dispatch(owner, "consumed-review-before-backup")

    baseline = ("--db", live, "--storage-key", old_key, "--revocations", ledger_path)
    assert run_operator("vault-backup", *baseline, "--backup", backup)["vault_rows"] == 2
    run_operator("revoke", "--revocations", ledger_path, "--credential-id", revoked.jti)
    assert run_operator("vault-rotate", *baseline, "--new-key", current_key)["rotated_rows"] == 2
    rotated = Vault(live, current, revocations=Revocations(ledger_path))
    assert rotated.restore(owner, protected) == RAW

    restored = ("--db", clean, "--storage-key", current_key, "--revocations", ledger_path)
    assert run_operator("vault-restore", *restored, "--backup", backup, "--backup-key", old_key)["vault_rows"] == 2
    reopened = Vault(clean, current, revocations=Revocations(ledger_path))
    assert reopened.restore(owner, protected) == RAW
    assert reopened.get_file(owner, file_id) == {"original": RAW}
    assert reopened.review_key() == rotated.review_key()
    with pytest.raises(GatewayError, match="credential_revoked"):
        authenticate(sign, "Bearer " + revoked_token, Revocations(ledger_path))
    with pytest.raises(GatewayError, match="approval_spent"):
        reserve_review_dispatch(owner, "consumed-review-before-backup")
    with pytest.raises(GatewayError):
        Vault(clean, old, revocations=ledger)
    assert RAW.encode() not in backup.read_bytes()
    assert RAW.encode() not in clean.read_bytes()
    assert current not in clean.read_bytes()
    assert "destination_exists" in run_operator(
        "vault-restore", *restored, "--backup", backup, "--backup-key", old_key, success=False,
    )
    change = rotated.mask(owner, "change-after-snapshot@example.invalid")
    live_current = ("--db", live, "--storage-key", current_key, "--revocations", ledger_path)
    assert run_operator("vault-restore", *live_current, "--backup", backup, "--backup-key", old_key,
                        "--replace")["vault_rows"] == 2
    repaired = Vault(live, current, revocations=Revocations(ledger_path))
    assert repaired.restore(owner, protected) == RAW
    with pytest.raises(GatewayError):
        repaired.restore(owner, change)
    with pytest.raises(GatewayError, match="credential_revoked"):
        authenticate(sign, "Bearer " + revoked_token, Revocations(ledger_path))


def test_recovery_rolls_back_a_killed_rotation_process(tmp_path):
    import select
    import subprocess
    import sys

    ledger_path = tmp_path / "revocations.db"
    database = tmp_path / "vault.db"
    ledger = Revocations.initialize(ledger_path)
    owner = resolve(ledger, signed_scope(ledger, "reveal"))
    vault = Vault(database, STORAGE_KEY, revocations=ledger)
    protected = vault.mask(owner, RAW)
    file_id = vault.put_file(owner, {"original": RAW})
    script = """
from pathlib import Path
import signal
import sys

from kavach_prerouter.security import Revocations, Vault

database, ledger_path = map(Path, sys.argv[1:])
vault = Vault(database, bytes(reversed(range(32))), revocations=Revocations(ledger_path))
seal = vault._seal
calls = 0
def interrupted(*args, **kwargs):
    global calls
    calls += 1
    if calls == 2:
        print("mid-rotation", flush=True)
        signal.pause()
    return seal(*args, **kwargs)
vault._seal = interrupted
vault.rotate_key(bytes([189]) * 32)
"""
    with subprocess.Popen(
        [sys.executable, "-c", script, str(database), str(ledger_path)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    ) as child:
        try:
            assert select.select([child.stdout], [], [], 15)[0]
            assert child.stdout.readline().strip() == b"mid-rotation"
        finally:
            child.kill()
            child.communicate(timeout=15)
    recovered = Vault(database, STORAGE_KEY, revocations=Revocations(ledger_path))
    assert recovered.restore(owner, protected) == RAW
    assert recovered.get_file(owner, file_id) == {"original": RAW}
    with pytest.raises(GatewayError):
        Vault(database, NEW_STORAGE_KEY, revocations=ledger)
