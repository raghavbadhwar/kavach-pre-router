import json
import logging
import sqlite3
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from kavach_prerouter.observability import audit_event, register_health, vault_ready
from kavach_prerouter.security import Vault


def test_local_readiness_watches_storage_and_policy_without_dispatch(tmp_path):
    db = tmp_path / "vault.db"
    vault = Vault(db, bytes(range(32)))
    policy = {"ready": True}
    app = FastAPI()
    register_health(app, vault, lambda: policy["ready"], None, None, set())
    with TestClient(app) as client:
        assert client.get("/livez").json()["status"] == "live"
        assert client.get("/readyz").json()["provider"] == "unchecked"
        policy["ready"] = False
        assert client.get("/readyz").status_code == 503
        policy["ready"] = True
        db.rename(tmp_path / "unmounted.db")
        assert client.get("/readyz").json()["local"] == {"vault": False, "policy": True}
        assert not db.exists()
        assert client.get("/livez").status_code == 200


def test_vault_ready_rejects_corrupt_and_busy_database(tmp_path):
    db = tmp_path / "vault.db"
    Vault(db, bytes(range(32)))
    with sqlite3.connect(db) as locker:
        locker.execute("BEGIN IMMEDIATE")
        assert not vault_ready(db)
    assert vault_ready(db)
    db.write_bytes(b"unreadable")
    assert not vault_ready(db)


def test_audit_discards_untrusted_values(caplog):
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        audit_event("review", "held")
        audit_event("dispatch", "denied", route="/confidential-thing")
        audit_event("confidential-event", "confidential-outcome")
    records = [json.loads(record.getMessage().split("kavach.audit ", 1)[1]) for record in caplog.records]
    assert [r["outcome"] for r in records] == ["held", "denied"]
    assert records[-1]["route"] == "other"
    assert "confidential" not in caplog.text
