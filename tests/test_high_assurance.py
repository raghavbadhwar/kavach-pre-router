"""Verify qualified disclosure and scoped review over public loopback APIs."""

import base64
import hashlib
import json
import subprocess
import sys

import httpx

from evaluation.harness import gateway
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.revocations import Revocations
from kavach_prerouter.security import Scope, authenticate, issue_token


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


def test_adviser_only_token_cannot_submit_review_reveal_or_use_external(tmp_path):
    ledger = Revocations.initialize(tmp_path / "revocations.sqlite")
    try:
        with fixture_provider() as local, fixture_provider() as external, \
                gateway(tmp_path, local, external, extra_env=config(ledger)) as (url, key, _), \
                httpx.Client(base_url=url, trust_env=False) as api:
            auth = headers(key, ledger, "workbench", "advise", adviser=True)
            path = "/internal/v1/advice"
            projection = {"backend": "local-structured", "evidence": [
                {"id": "E1", "status": "exception", "unit": "rupees"},
            ], "issueCount": 1, "omitted": 0}
            assert chat(api, auth).status_code == 403
            assert api.get("/v1/models", headers=auth).status_code == 403
            assert api.get("/v1/files/file_123/content", headers=auth).status_code == 403
            assert api.get("/internal/v1/reviews/review_123", headers=auth).status_code == 403
            assert api.post(path, headers=auth, json={**projection, "backend": "synthetic-external"}).status_code == 403
            assert not local.requests and not external.requests
            reply = api.post(path, headers=auth, json=projection)
            assert reply.status_code == 200 and reply.json()["state"] == "accepted"
            assert len(local.requests) == 1 and not external.requests
            scope = authenticate(key, auth["Authorization"], ledger)
            ledger.revoke(scope.jti)
            assert api.post(path, headers=auth, json=projection).status_code == 401
            assert len(local.requests) == 1 and not external.requests
    finally:
        ledger.close()


def test_qualified_model_projection_keeps_the_authenticated_task_source_separate(tmp_path):
    ledger = Revocations.initialize(tmp_path / "revocations.sqlite")
    chat_path, responses_path = "/v1/chat/completions", "/v1/responses"
    current = {"role": "user", "content": "Please assess the current record."}
    prior = {"role": "user", "content": SAFE}
    tool = {"role": "tool", "tool_call_id": "call_ledger", "content": SAFE}
    function_output = {"type": "function_call_output", "call_id": "call_ledger", "output": SAFE}
    multipart_record = {"role": "user", "content": [
        {"type": "text", "text": "Proposed payment:"},
        {"type": "text", "text": "INR 1200"},
    ]}
    with fixture_provider() as local, fixture_provider() as external:
        with gateway(tmp_path, local, external, extra_env=config(ledger)) as (url, key, _), httpx.Client(
            base_url=url, trust_env=False,
        ) as api:
            submit = headers(key, ledger, "submitter", "submit")
            review = headers(key, ledger, "reviewer", "review", "reveal")
            cases = (
                (chat_path, {"messages": [tool, current]}, "messages", [tool, current]),
                (responses_path, {"input": [function_output, current]}, "input", [function_output, current]),
                (chat_path, {"messages": [prior, current]}, "messages", [prior, current]),
                (responses_path, {"input": [prior, current]}, "input", [prior, current]),
                (chat_path, {"messages": [multipart_record]}, "messages", [multipart_record]),
                (chat_path, {"messages": [tool]}, "messages", [tool]),
            )
            for path, payload, source_key, original in cases:
                held = api.post(path, headers=submit, json={"model": MODEL, **payload})
                assert held.status_code == 202, held.json()
                assert held.json()["sha256"] is None
                assert "source" not in held.json()
                review_id = held.json()["review_id"]
                inspected = api.get(f"/internal/v1/reviews/{review_id}", headers=review)
                assert inspected.status_code == 200, inspected.json()
                source = inspected.json()["source"]["text"]
                assert json.loads(source)[source_key] == original
                assert not local.requests and not external.requests

            # The independently complete user record remains usable even when
            # the request includes a distinct prior tool result.
            valid = {"role": "user", "content": STAGED}
            reply = api.post(chat_path, headers=submit, json={"model": MODEL, "messages": [tool, valid]})
            assert reply.status_code == 200, reply.json()
            assert projected(local) == {"currency": "INR", "proposed_payment": 1400}
            assert b"bridge terms" not in local.requests[-1]["body"]
            assert len(local.requests) == 1 and not external.requests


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


def operator(*arguments):
    result = subprocess.run(
        [sys.executable, "-m", "kavach_prerouter.operator", *(str(arg) for arg in arguments)],
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_old_review_snapshot_cannot_repeat_after_storage_rotation(tmp_path):
    ledger = Revocations.initialize(tmp_path / "revocations.sqlite")
    old_key = tmp_path / "storage.key"
    new_key = tmp_path / "new.key"
    live_vault = tmp_path / "vault.db"
    reviews = tmp_path / "vault.reviews.sqlite"
    backup_dir = tmp_path / "paired-backup"
    vault_snapshot = backup_dir / "vault.sqlite"
    review_snapshot = backup_dir / "review.sqlite"
    restored_dir = tmp_path / "paired-restore"
    recovered_vault = restored_dir / "vault.sqlite"
    recovered_reviews = restored_dir / "review.sqlite"
    with fixture_provider() as local:
        with gateway(tmp_path, local, extra_env=config(ledger)) as (url, key, _), httpx.Client(
            base_url=url, trust_env=False
        ) as api:
            submitter = headers(key, ledger, "submitter", "submit")
            reviewer = headers(key, ledger, "reviewer", "review", "reveal")
            withdrawn = headers(key, ledger, "withdrawn", "review", "reveal")
            base = "/internal/v1/reviews/" + chat(api, submitter, UNKNOWN).json()["review_id"]
            held = "/internal/v1/reviews/" + chat(api, submitter, UNKNOWN).json()["review_id"]
            superseded = "/internal/v1/reviews/" + chat(api, submitter, UNKNOWN).json()["review_id"]
            confirmation, wire = stage_and_approve(api, base, reviewer)
            stale_confirmation, _ = stage_and_approve(api, superseded, reviewer)
            backup = operator(
                "vault-backup", "--db", live_vault, "--storage-key", old_key,
                "--revocations", ledger.path, "--backup", vault_snapshot, "--reviews", reviews,
                "--review-backup", review_snapshot,
            )
            assert backup["review_rows"] == 3
            edited = api.put(superseded, headers=reviewer,
                             json={"version": stale_confirmation["version"], "text": "Proposed payment: INR 1500."})
            assert edited.status_code == 200 and edited.json()["version"] > stale_confirmation["version"]
            assert api.post(base + "/dispatch", headers=submitter, json=confirmation).status_code == 200
            assert local.requests[-1]["body"] == wire

        revoked_actor = authenticate(key, withdrawn["Authorization"], ledger)
        ledger.revoke(revoked_actor.jti)
        operator("keygen", "--output", new_key)
        operator("vault-rotate", "--db", live_vault, "--storage-key", old_key,
                 "--revocations", ledger.path, "--new-key", new_key)
        assert operator("vault-verify", "--db", live_vault, "--storage-key", new_key,
                        "--revocations", ledger.path, "--reviews", reviews)["review_rows"] == 3
        restored = operator(
            "vault-restore", "--db", recovered_vault, "--storage-key", new_key,
            "--revocations", ledger.path, "--backup", vault_snapshot, "--backup-key", old_key,
            "--reviews", recovered_reviews, "--review-backup", review_snapshot,
        )
        assert restored["review_rows"] == 3
        restored_config = config(ledger, KAVACH_DB=str(recovered_vault),
                                 KAVACH_REVIEW_DB=str(recovered_reviews),
                                 KAVACH_STORAGE_KEY_FILE=str(new_key))
        with gateway(tmp_path, local, extra_env=restored_config) as (url, _, _), httpx.Client(
            base_url=url, trust_env=False
        ) as api:
            readback = api.get(held, headers=reviewer).json()
            assert readback["state"] == "held" and readback["source"]["text"] == UNKNOWN
            assert api.get(held, headers=withdrawn).status_code == 401
            assert api.get(base, headers=reviewer).json()["state"] == "approved"
            spent = api.post(base + "/dispatch", headers=submitter, json=confirmation)
            assert spent.status_code == 409 and spent.json()["error"]["code"] == "approval_spent"
            assert api.get(superseded, headers=reviewer).json()["state"] == "approved"
            stale = api.post(superseded + "/dispatch", headers=submitter, json=stale_confirmation)
            assert stale.status_code == 409 and stale.json()["error"]["code"] == "approval_stale"
            assert len(local.requests) == 1


def test_revoked_reviewer_cannot_dispatch_an_already_approved_review(tmp_path):
    ledger = Revocations.initialize(tmp_path / "revocations.sqlite")
    with fixture_provider() as local:
        with gateway(tmp_path, local, extra_env=config(ledger)) as (url, key, _), httpx.Client(
            base_url=url, trust_env=False
        ) as api:
            submit = headers(key, ledger, "submitter", "submit")
            review = headers(key, ledger, "reviewer", "review")
            base = "/internal/v1/reviews/" + chat(api, submit, UNKNOWN).json()["review_id"]
            confirmation, _ = stage_and_approve(api, base, review)
            actor = authenticate(key, review["Authorization"], ledger)
            ledger.revoke(actor.jti)
            response = api.post(base + "/dispatch", headers=submit, json=confirmation)
            assert response.status_code == 401 and response.json()["error"]["code"] == "credential_revoked"
            assert not local.requests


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


def test_reviewed_file_uses_the_exact_approved_multipart_bytes(tmp_path):
    ledger = Revocations.initialize(tmp_path / "revocations.sqlite")
    with fixture_provider() as local:
        with gateway(tmp_path, local, extra_env=config(ledger)) as (url, key, _), httpx.Client(
            base_url=url, trust_env=False
        ) as api:
            submit = headers(key, ledger, "submitter", "submit")
            reviewer = headers(key, ledger, "reviewer", "review")
            held = api.post("/v1/files", headers=submit, data={"purpose": "user_data"},
                            files={"file": ("ambiguous.txt", UNKNOWN, "text/plain")})
            assert held.status_code == 202 and not local.requests
            base = "/internal/v1/reviews/" + held.json()["review_id"]
            assert "source" not in api.get(base, headers=reviewer).json()
            confirmation, wire = stage_and_approve(api, base, reviewer)
            assert b"document.txt" in wire and UNKNOWN.encode() not in wire
            sent = api.post(base + "/dispatch", headers=submit, json=confirmation)
            assert sent.status_code == 200, sent.json()
            assert local.requests[-1]["body"] == wire
            reveal = headers(key, ledger, "submitter", "reveal")
            file_id = sent.json()["id"]
            assert api.get(f"/v1/files/{file_id}/content", headers=reveal).text == UNKNOWN


def test_only_a_signed_reveal_scope_restores_explicit_reference(tmp_path):
    ledger = Revocations.initialize(tmp_path / "revocations.sqlite")
    contact = "qualification.reference@example.invalid"
    source = f"Proposed payment: INR 1200. Reference: {contact}."
    with fixture_provider() as local:
        with gateway(tmp_path, local, extra_env=config(ledger)) as (url, key, _), httpx.Client(
            base_url=url, trust_env=False
        ) as api:
            submit = headers(key, ledger, "submitter", "submit")
            reveal = headers(key, ledger, "submitter", "submit", "reveal")
            ordinary = chat(api, submit, source)
            assert ordinary.status_code == 200, ordinary.json()
            token = projected(local)["reference"]
            assert token.startswith("<KAVACH_") and contact.encode() not in local.requests[-1]["body"]
            assert token in ordinary.json()["choices"][0]["message"]["content"]
            rehydrated = chat(api, reveal, source)
            assert rehydrated.status_code == 200
            assert contact in rehydrated.json()["choices"][0]["message"]["content"]
            counterfeit = chat(api, submit, f"Proposed payment: INR 1200. Reference: {token}.")
            assert counterfeit.status_code == 422 and len(local.requests) == 2


def test_qualified_single_record_table_limits_fields_and_returns_exact_original(tmp_path):
    ledger = Revocations.initialize(tmp_path / "revocations.sqlite")
    with fixture_provider() as local, gateway(tmp_path, local, extra_env=config(ledger)) as (
        url, key, _
    ), httpx.Client(base_url=url, trust_env=False) as api:
        auth = headers(key, ledger, "submitter", "submit", "reveal")
        source = b'currency,monthly_income,existing_payment,proposed_payment\r\n"INR",89761,4144,7429\r\n'

        def upload(content):
            return api.post("/v1/files", headers=auth, data={"purpose": "user_data"},
                            files={"file": ("private-ledger.csv", content, "text/csv")})

        sent = upload(source)
        assert sent.status_code == 200, sent.json()
        wire = local.requests[-1]["body"]
        assert b'{"currency":"INR","proposed_payment":7429}' in wire
        assert all(private not in wire for private in (b"private-ledger", b"89761", b"4144"))
        assert api.get("/v1/files/" + sent.json()["id"] + "/content", headers=auth).content == source
        for ambiguous in (source + b"INR,83091,9191,9491\r\n",
                          source.replace(b"monthly_income", b"private_note"),
                          source.replace(b"89761", b"=ROW()"),
                          source.replace(b"monthly_income", b"proposed_payment")):
            held = upload(ambiguous)
            assert held.status_code == 202 and held.json()["state"] == "held"
        assert len(local.requests) == 1


def test_retiring_an_allowed_model_invalidates_pending_dispatch(tmp_path):
    ledger = Revocations.initialize(tmp_path / "revocations.sqlite")
    with fixture_provider() as local:
        with gateway(tmp_path, local, extra_env=config(ledger)) as (url, key, _), httpx.Client(
            base_url=url, trust_env=False
        ) as api:
            submit = headers(key, ledger, "submitter", "submit")
            reviewer = headers(key, ledger, "reviewer", "review")
            path = "/internal/v1/reviews/" + chat(api, submit, UNKNOWN).json()["review_id"]
            approval, _ = stage_and_approve(api, path, reviewer)
            assert local.requests == []
        with gateway(tmp_path, local, extra_env=config(ledger, KAVACH_MODELS="replacement-model")) as (
            url, _, _
        ), httpx.Client(base_url=url, trust_env=False) as api:
            response = api.post(path + "/dispatch", headers=submit, json=approval)
            assert response.status_code == 409
            assert local.requests == []
