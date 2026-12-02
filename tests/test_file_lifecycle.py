"""Lifecycle receipts must outlive a gateway restart and its content snapshots."""

from contextlib import closing
import sqlite3

import httpx

from evaluation.harness import gateway
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.revocations import Revocations
from kavach_prerouter.security import Scope, issue_token


def auth(key, ledger, capability, application="billing"):
    scope = Scope("tenant", "matter", "session", domain="banking", task="payment-summary",
                  actor=capability, capabilities=frozenset({capability}), application=application)
    return {"Authorization": "Bearer " + issue_token(key, scope, revocations=ledger)}


def copy_database(source, destination):
    with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(destination)) as dst:
        src.backup(dst)


def test_deletion_blocks_new_reads_and_survives_a_provider_retry_and_backup_restore(tmp_path):
    ledger = Revocations.initialize(tmp_path / "authority.sqlite")
    settings = {"KAVACH_PROFILE": "high-assurance", "KAVACH_REVOCATION_DB": str(ledger.path)}
    with closing(ledger), fixture_provider() as local, fixture_provider() as external:
        with gateway(tmp_path, local, external, extra_env=settings) as (url, key, _), httpx.Client(
            base_url=url, trust_env=False,
        ) as api:
            submit = auth(key, ledger, "submit")
            reveal = auth(key, ledger, "reveal")
            upload = api.post("/v1/files", headers=submit, data={"purpose": "user_data"},
                              files={"file": ("source.txt", "Proposed payment: INR 1200.", "text/plain")})
            assert upload.status_code == 200, upload.text
            identifier = upload.json()["id"]
            file_path = "/v1/files/" + identifier
            journal = "/internal/v1/file-lifecycle/" + identifier
            assert api.delete(file_path, headers=reveal).status_code == 403
            delete = auth(key, ledger, "delete")
            operator = auth(key, ledger, "operate")
            assert api.delete(file_path, headers=auth(key, ledger, "delete", "other")).status_code == 404
            assert api.put(journal + "/hold", headers=delete, json={"hold": True}).status_code == 403
            assert api.put(journal + "/hold", headers=operator, json={"hold": True}).status_code == 200
            assert api.delete(file_path, headers=delete).status_code == 409
            assert api.get(file_path + "/content", headers=reveal).status_code == 200
            assert api.put(journal + "/hold", headers=operator, json={"hold": False}).status_code == 200

            copy_database(tmp_path / "vault.db", tmp_path / "before.sqlite")
            local.unavailable = True
            waiting = api.delete(file_path, headers=delete)
            assert waiting.status_code == 202, waiting.text
            receipt = waiting.json()
            assert receipt["state"] == "deleting"
            assert receipt["original"] == "purged"
            assert receipt["provider"] == "pending"
            assert receipt["backup_media"] == "unverified"
            assert api.get(file_path + "/content", headers=reveal).status_code == 404
            attempts = len(local.requests)
            request = {"model": "kavach-echo", "messages": [{"role": "user", "content": [
                {"type": "file", "file": {"file_id": identifier}},
            ]}]}
            assert api.post("/v1/chat/completions", json=request, headers=submit).status_code == 404
            assert len(local.requests) == attempts

        copy_database(tmp_path / "before.sqlite", tmp_path / "vault.db")
        local.unavailable = False
        with gateway(tmp_path, local, external, extra_env=settings) as (url, key, _), httpx.Client(
            base_url=url, trust_env=False,
        ) as api:
            assert api.get(file_path + "/content", headers=reveal).status_code == 404
            assert api.get(journal, headers=delete).json() == receipt
            finished = api.delete(file_path, headers=delete)
            assert finished.status_code == 200, finished.text
            assert finished.json()["state"] == "deleted"
            assert finished.json()["provider"] == "absent"
            assert not local.files
            attempts = len(local.requests)
            assert api.delete(file_path, headers=delete).json() == finished.json()
            assert len(local.requests) == attempts and not external.requests
            assert all(b"Proposed payment" not in call["body"] for call in local.requests
                       if call["method"] == "DELETE")
