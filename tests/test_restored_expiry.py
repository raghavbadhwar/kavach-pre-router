"""Observe recovered file expiry using the real gateway and wall clock."""

import json
import subprocess
import sys
import time

import httpx

from evaluation.harness import gateway
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.revocations import Revocations
from kavach_prerouter.security import Scope, issue_token


def test_clean_restored_files_expire(tmp_path):
    live = tmp_path / "live"
    live.mkdir()
    archive, restored = tmp_path / "backup", tmp_path / "recovered"
    ledger = Revocations.initialize(tmp_path / "authority" / "revocations.sqlite")
    active = {"KAVACH_PROFILE": "high-assurance", "KAVACH_REVOCATION_DB": str(ledger.path)}
    ttl = 6

    def recover(command, database, reviews):
        result = subprocess.run([
            sys.executable, "-m", "kavach_prerouter.operator", command,
            "--db", str(database), "--storage-key", str(live / "storage.key"),
            "--revocations", str(ledger.path), "--backup", str(archive / "vault.db"),
            "--reviews", str(reviews), "--review-backup", str(archive / "review.db"),
        ], check=True, capture_output=True, text=True, timeout=30)
        assert json.loads(result.stdout)["vault_rows"] == 2  # Original and compact qualified reference.

    with fixture_provider() as local, fixture_provider() as external:
        with gateway(live, local, external, ttl=ttl, extra_env=active) as (origin, key, old_pid), httpx.Client(
            base_url=origin, trust_env=False, timeout=10,
        ) as api:
            scope = Scope("expiry-tenant", "same-matter", "same-conversation", domain="banking",
                          task="payment-summary", actor="expiry-client",
                          capabilities=frozenset({"submit", "reveal"}))
            headers = {"Authorization": "Bearer " + issue_token(key, scope, revocations=ledger)}
            source = b"Proposed payment: INR 20760.\nPrivate note: fictional verified original.\n"
            upload = api.post("/v1/files", headers=headers, data={"purpose": "user_data"},
                              files={"file": ("expiry-fixture.txt", source, "text/plain")})
            last_possible_expiration = time.monotonic() + ttl + 1
            assert upload.status_code == 200, upload.json()
            file_id = upload.json()["id"]
            endpoint = f"/v1/files/{file_id}/content"
            on_time = api.get(endpoint, headers=headers)
            assert on_time.status_code == 200 and on_time.content == source
            recover("vault-backup", live / "vault.db", live / "vault.reviews.sqlite")

        assert not restored.exists()
        recover("vault-restore", restored / "vault.db", restored / "review.db")
        active.update(KAVACH_DB=str(restored / "vault.db"), KAVACH_REVIEW_DB=str(restored / "review.db"))
        with gateway(live, local, external, ttl=ttl, extra_env=active) as (origin, _, new_pid), httpx.Client(
            base_url=origin, trust_env=False, timeout=10,
        ) as api:
            assert new_pid != old_pid
            time.sleep(max(0, last_possible_expiration - time.monotonic()))
            expired = api.get(endpoint, headers=headers)
            assert expired.status_code == 404 and expired.json()["error"]["code"] == "file_not_found"
            reference = api.post("/v1/responses", headers=headers, json={
                "model": "kavach-echo",
                "input": [{"role": "user", "content": [{"type": "input_file", "file_id": file_id}]}],
            })
            assert reference.status_code == 404 and reference.json()["error"]["code"] == "file_not_found"
            assert source not in expired.content and source not in reference.content
            assert len(local.requests) == 1 and external.requests == []
