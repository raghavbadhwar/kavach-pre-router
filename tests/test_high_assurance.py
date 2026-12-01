"""Verify qualified disclosure and scoped review over public loopback APIs."""

import base64
import hashlib
import json
import shutil
import sqlite3
from contextlib import closing

import httpx

from evaluation.harness import gateway
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.revocations import Revocations
from kavach_prerouter.security import Scope, Vault, issue_token


MODEL = "kavach-echo"
SAFE = "Proposed payment: INR 1200. Private note: unusual sealed bridge terms."
UNKNOWN = "Unverified memo. PAN ZZZPZ4571Q. Proposed payment may be INR 1300 or 1400."
STAGED = "Proposed payment: INR 1400."


def config(ledger, **extra):
    return {"KAVACH_PROFILE": "high-assurance", "KAVACH_REVOCATION_DB": str(ledger.path), **extra}


def headers(key, ledger, actor, *capabilities, tenant="tenant-a", task="payment-summary", adviser=False):
    scope = Scope(tenant, "matter", "session", domain="banking", task=task, actor=actor,
                  capabilities=frozenset(capabilities), adviser=adviser)
    return {"Authorization": "Bearer " + issue_token(key, scope, revocations=ledger)}


def chat(api, auth, text=SAFE, **extra):
    return api.post("/v1/chat/completions", headers=auth, json={
        "model": MODEL, "messages": [{"role": "user", "content": text}], **extra,
    })


def projected(provider):
    return json.loads(json.loads(provider.requests[-1]["body"])["messages"][-1]["content"])


def stage_and_approve(api, base, reviewer, version=1):
    stage = api.put(base, headers=reviewer, json={"version": version, "text": STAGED})
    assert stage.status_code == 200, stage.json()
    detail = stage.json()
    wire = base64.b64decode(detail["bytes_b64"], validate=True)
    assert hashlib.sha256(wire).hexdigest() == detail["sha256"]
    confirmation = {field: detail[field] for field in ("version", "sha256")}
    approved = api.post(base + "/approve", headers=reviewer, json=confirmation)
    assert approved.status_code == 200 and approved.json()["state"] == "approved"
    return confirmation, wire


def test_safe_public_paths_and_hold_before_any_provider_io(tmp_path):
    ledger = Revocations.initialize(tmp_path / "revocations.sqlite")
    with fixture_provider() as local, fixture_provider() as external:
        with gateway(tmp_path, local, external, extra_env=config(ledger)) as (url, key, _), httpx.Client(
            base_url=url, trust_env=False
        ) as api:
            auth = headers(key, ledger, "submitter", "submit", "reveal")
            legacy = {"Authorization": "Bearer " + issue_token(key, Scope("tenant-a", "matter", "session"))}
            assert chat(api, legacy).status_code == 403
            assert api.get("/v1/models", headers=auth).status_code == 200
            assert local.requests == []
            reply = chat(api, auth, temperature=1.873, top_p=0.879, max_tokens=829717, tools=[{"type": "function", "function": {
                "name": "opaque_tool", "description": "private schema label",
                "parameters": {"type": "object", "properties": {"secret_property": {"type": "string"}}},
            }}])
            assert reply.status_code == 200, reply.json()
            assert projected(local) == {"currency": "INR", "proposed_payment": 1200}
            assert b"private schema" not in local.requests[-1]["body"]
            assert b"bridge terms" not in local.requests[-1]["body"]
            for hidden_setting in (b"1.873", b"0.879", b"829717"):
                assert hidden_setting not in local.requests[-1]["body"]
            response = api.post("/v1/responses", headers=auth, json={"model": MODEL, "input": SAFE})
            assert response.status_code == 200, response.json()
            assert b"bridge terms" not in local.requests[-1]["body"]
            embeddings = api.post("/v1/embeddings", headers=auth, json={"model": MODEL, "input": [SAFE]})
            assert embeddings.status_code == 200, embeddings.json()
            assert len(embeddings.json()["data"][0]["embedding"]) == 3
            held = chat(api, auth, UNKNOWN)
            assert held.status_code == 202 and held.json()["state"] == "held"
            assert held.json()["sha256"] is None
            assert len(local.requests) == 3 and not external.requests
            assert UNKNOWN.encode() not in (tmp_path / "vault.reviews.sqlite").read_bytes()
            adviser = headers(key, ledger, "submitter", "submit", adviser=True)
            prohibited = api.post("/internal/v1/advice", headers=adviser,
                                  json={"backend": "synthetic-external"})
            assert prohibited.status_code == 403 and not external.requests


def test_review_persists_after_restart_and_binds_wire_scope_and_actor(tmp_path):
    ledger = Revocations.initialize(tmp_path / "revocations.sqlite")
    with fixture_provider() as local:
        with gateway(tmp_path, local, extra_env=config(ledger)) as (url, key, first), httpx.Client(
            base_url=url, trust_env=False
        ) as api:
            submitter = headers(key, ledger, "submitter", "submit")
            reviewer = headers(key, ledger, "reviewer", "review")
            held = chat(api, submitter, UNKNOWN)
            assert held.status_code == 202
            base = "/internal/v1/reviews/" + held.json()["review_id"]
            assert not local.requests
        with gateway(tmp_path, local, extra_env=config(ledger)) as (url, _, second), httpx.Client(
            base_url=url, trust_env=False
        ) as api:
            assert first != second
            assert api.get(base, headers=submitter).status_code == 403
            for wrong in (
                headers(key, ledger, "reviewer", "review", tenant="tenant-b"),
                headers(key, ledger, "reviewer", "review", task="affordability"),
            ):
                assert api.get(base, headers=wrong).status_code == 404
            unreadable = api.get(base, headers=reviewer).json()
            assert "source" not in unreadable and unreadable["bytes_b64"] is None
            rehydrating = headers(key, ledger, "reviewer", "review", "reveal")
            assert api.get(base, headers=rehydrating).json()["source"]["text"] == UNKNOWN
            same_actor = headers(key, ledger, "submitter", "review")
            assert api.put(base, headers=same_actor, json={"version": 1, "text": STAGED}).status_code == 403
            confirmation, wire = stage_and_approve(api, base, reviewer)
            assert not local.requests
            wrong_digest = {**confirmation, "sha256": "0" * 64}
            assert api.post(base + "/dispatch", headers=submitter, json=wrong_digest).status_code == 409
            impostor = headers(key, ledger, "other", "submit")
            assert api.post(base + "/dispatch", headers=impostor, json=confirmation).status_code == 403
            assert api.post(base + "/dispatch", headers=submitter, json=confirmation).status_code == 200
            assert local.requests[-1]["body"] == wire
            assert api.post(base + "/dispatch", headers=submitter, json=confirmation).status_code == 409
            assert len(local.requests) == 1


def test_old_review_snapshot_cannot_repeat_after_storage_rotation(tmp_path):
    ledger = Revocations.initialize(tmp_path / "revocations.sqlite")
    reviews = tmp_path / "vault.reviews.sqlite"
    snapshot = tmp_path / "old-review.sqlite"
    with fixture_provider() as local:
        with gateway(tmp_path, local, extra_env=config(ledger)) as (url, key, _), httpx.Client(
            base_url=url, trust_env=False
        ) as api:
            submitter = headers(key, ledger, "submitter", "submit")
            reviewer = headers(key, ledger, "reviewer", "review")
            base = "/internal/v1/reviews/" + chat(api, submitter, UNKNOWN).json()["review_id"]
            held = "/internal/v1/reviews/" + chat(api, submitter, UNKNOWN).json()["review_id"]
            confirmation, wire = stage_and_approve(api, base, reviewer)
            with closing(sqlite3.connect(reviews)) as source, closing(sqlite3.connect(snapshot)) as target:
                source.backup(target)
            snapshot.chmod(0o600)
            assert api.post(base + "/dispatch", headers=submitter, json=confirmation).status_code == 200
            assert local.requests[-1]["body"] == wire

        storage_key = tmp_path / "storage.key"
        Vault(tmp_path / "vault.db", bytes.fromhex(storage_key.read_text().strip()),
              revocations=ledger).rotate_key(b"b" * 32)
        storage_key.write_text((b"b" * 32).hex() + "\n")
        shutil.copyfile(snapshot, reviews)
        with gateway(tmp_path, local, extra_env=config(ledger)) as (url, _, _), httpx.Client(
            base_url=url, trust_env=False
        ) as api:
            assert api.get(held, headers=reviewer).json()["state"] == "held"
            assert api.get(base, headers=reviewer).json()["state"] == "approved"
            spent = api.post(base + "/dispatch", headers=submitter, json=confirmation)
            assert spent.status_code == 409 and spent.json()["error"]["code"] == "approval_spent"
            assert len(local.requests) == 1


def test_qualified_files_require_current_policy_and_reveal(tmp_path):
    ledger = Revocations.initialize(tmp_path / "revocations.sqlite")
    with fixture_provider() as local:
        with gateway(tmp_path, local, extra_env=config(ledger)) as (url, key, _), httpx.Client(
            base_url=url, trust_env=False
        ) as api:
            submit = headers(key, ledger, "submitter", "submit")
            reveal = headers(key, ledger, "submitter", "submit", "reveal")
            upload = api.post("/v1/files", headers=submit, data={"purpose": "user_data"},
                              files={"file": ("secret.txt", SAFE, "text/plain")})
            assert upload.status_code == 200, upload.json()
            file_id = upload.json()["id"]
            assert upload.json()["filename"] == "document.txt"
            assert b"bridge terms" not in local.requests[-1]["body"]
            assert b"secret.txt" not in local.requests[-1]["body"]
            assert api.get(f"/v1/files/{file_id}/content", headers=submit).status_code == 403
            assert api.get(f"/v1/files/{file_id}/content", headers=reveal).text == SAFE
            source = {"model": MODEL, "messages": [{"role": "user", "content": [
                {"type": "file", "file": {"file_id": file_id}},
            ]}]}
            assert api.post("/v1/chat/completions", headers=submit, json=source).status_code == 200
            assert len(local.requests) == 2
        policy = tmp_path / "policy.json"
        policy.write_text('{"schema_version":1,"enabled":{"banking":["payment-summary"]}}')
        with gateway(tmp_path, local, extra_env=config(ledger, KAVACH_POLICY_FILE=str(policy))) as (
            url, _, _
        ), httpx.Client(base_url=url, trust_env=False) as api:
            refused = api.post("/v1/chat/completions", headers=submit, json=source)
            assert refused.status_code == 404, refused.json()
            assert len(local.requests) == 2
