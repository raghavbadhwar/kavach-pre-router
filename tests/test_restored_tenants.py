"""Prove tenant ownership survives recovery through the public gateway."""

import json
import subprocess
import sys

import httpx

from evaluation.harness import gateway
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.revocations import Revocations
from kavach_prerouter.security import TOKEN, Scope, authenticate, issue_token


MODEL = "kavach-echo"
PAYMENT = "Proposed payment: INR 13430."
CONTACTS = {
    "after-restore-a": "restored.spruce@example.invalid",
    "after-restore-b": "restored.linden@example.invalid",
}


def operator(command, *arguments):
    run = subprocess.run(
        [sys.executable, "-m", "kavach_prerouter.operator", command, *map(str, arguments)],
        capture_output=True, text=True, timeout=30, check=True,
    )
    return json.loads(run.stdout)


def doc_request(client, authorization, file_id):
    return client.post("/v1/responses", headers=authorization, json={
        "model": MODEL,
        "input": [{"role": "user", "content": [{"type": "input_file", "file_id": file_id}]}],
    })


def test_clean_restored_state_does_not_reveal_to_another_tenant(tmp_path):
    live = tmp_path / "live"
    live.mkdir()
    snapshot = tmp_path / "snapshot"
    recovered = tmp_path / "new-directory"
    ledger = Revocations.initialize(tmp_path / "authority" / "revocations.sqlite")
    config = {"KAVACH_PROFILE": "high-assurance", "KAVACH_REVOCATION_DB": str(ledger.path)}
    auth, originals, files, markers = {}, {}, {}, {}

    with fixture_provider() as local, fixture_provider() as external:
        with gateway(live, local, external, extra_env=config) as (origin, key, first_pid), httpx.Client(
            base_url=origin, trust_env=False, timeout=10,
        ) as client:
            identities = set()
            for tenant, contact in CONTACTS.items():
                scope = Scope(tenant, "shared-matter", "shared-conversation", domain="banking",
                              task="payment-summary", actor="shared-role",
                              capabilities=frozenset({"submit", "reveal"}))
                authorization = "Bearer " + issue_token(key, scope, revocations=ledger)
                identity = authenticate(key, authorization, ledger)
                assert (identity.tenant, identity.matter, identity.session) == (
                    tenant, "shared-matter", "shared-conversation",
                )
                identities.add(identity.jti)
                auth[tenant] = {"Authorization": authorization}
                originals[tenant] = (PAYMENT + f" Reference: {contact}.\nPrivate note: {tenant} fictional original.\n").encode()
                uploaded = client.post("/v1/files", headers=auth[tenant], data={"purpose": "user_data"},
                                       files={"file": (tenant + ".txt", originals[tenant], "text/plain")})
                assert uploaded.status_code == 200, uploaded.json()
                file_id = files[tenant] = uploaded.json()["id"]
                before = client.get(f"/v1/files/{file_id}/content", headers=auth[tenant])
                assert before.status_code == 200 and before.content == originals[tenant]

                reply = client.post("/v1/chat/completions", headers=auth[tenant], json={
                    "model": MODEL, "messages": [{"role": "user", "content": PAYMENT + f" Reference: {contact}."}],
                })
                assert reply.status_code == 200, reply.json()
                body = json.loads(local.requests[-1]["body"])
                projection = json.loads(body["messages"][-1]["content"])
                marker = markers[tenant] = projection["reference"]
                assert TOKEN.fullmatch(marker)
                assert json.loads(reply.json()["choices"][0]["message"]["content"])["reference"] == contact
            assert len(identities) == len(set(files.values())) == len(set(markers.values())) == 2

            backup = operator(
                "vault-backup", "--db", live / "vault.db", "--storage-key", live / "storage.key",
                "--revocations", ledger.path, "--backup", snapshot / "vault.db",
                "--reviews", live / "vault.reviews.sqlite", "--review-backup", snapshot / "reviews.db",
            )
            assert backup["vault_rows"] == 4 and backup["review_rows"] == 0
            assert client.get("/readyz").status_code == 200

        assert not recovered.exists()
        restored = operator(
            "vault-restore", "--db", recovered / "vault.db", "--storage-key", live / "storage.key",
            "--revocations", ledger.path, "--backup", snapshot / "vault.db",
            "--reviews", recovered / "reviews.db", "--review-backup", snapshot / "reviews.db",
        )
        assert restored["vault_rows"] == 4 and restored["review_rows"] == 0
        clean_config = {**config, "KAVACH_DB": str(recovered / "vault.db"),
                        "KAVACH_REVIEW_DB": str(recovered / "reviews.db")}
        with gateway(live, local, external, extra_env=clean_config) as (origin, same_key, new_pid), httpx.Client(
            base_url=origin, trust_env=False, timeout=10,
        ) as client:
            assert new_pid != first_pid and same_key == key
            for owner, outsider in (tuple(CONTACTS), tuple(reversed(CONTACTS))):
                file_path = f"/v1/files/{files[owner]}/content"
                count = len(local.requests)
                revealed = client.get(file_path, headers=auth[owner])
                assert revealed.status_code == 200 and revealed.content == originals[owner]
                denied = client.get(file_path, headers=auth[outsider])
                assert denied.status_code == 404 and denied.json()["error"]["code"] == "file_not_found"
                rejected = doc_request(client, auth[outsider], files[owner])
                assert rejected.status_code == 404 and rejected.json()["error"]["code"] == "file_not_found"
                assert len(local.requests) == count

                # Only provider output carries the exact pre-backup marker.
                # There is no new input containing the original to re-mint it.
                local.forced_text = markers[owner]
                revealed_marker = doc_request(client, auth[owner], files[owner])
                assert revealed_marker.status_code == 200, revealed_marker.json()
                result = revealed_marker.json()
                assert json.loads(result["output"][0]["content"][0]["text"])["reference"] == CONTACTS[owner]
                assert result["kavach_verification"]["state"] == "locally_corrected"
                assert len(local.requests) == count + 1

                # The outsider may use their own file, but their response cannot
                # rehydrate the owner's marker from the recovered vault.
                denied_marker = doc_request(client, auth[outsider], files[outsider])
                assert denied_marker.status_code == 422
                assert denied_marker.json()["error"]["code"] == "invalid_vault_token"
                assert len(local.requests) == count + 2
                for response in (denied, rejected, denied_marker):
                    assert CONTACTS[owner] not in response.text and markers[owner] not in response.text
                    assert originals[owner] not in response.content

        assert len(local.requests) == 8 and external.requests == []
        for request in local.requests:
            assert all(contact.encode() not in request["body"] for contact in CONTACTS.values())
            assert all(name.encode() not in request["body"] for name in CONTACTS)
