"""File lifecycle recovery, retention and in-flight boundaries."""

import asyncio
from contextlib import closing
import json
import sqlite3
import subprocess
import sys
from threading import Event
import time

import httpx
import pytest

from evaluation.harness import create_keys, gateway
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.app import create_app
from kavach_prerouter.errors import GatewayError
from kavach_prerouter.revocations import Revocations
from kavach_prerouter.security import Scope, Sender, Vault, issue_token


LIFECYCLE = "/internal/v1/file-lifecycle"
REVIEWS = "/internal/v1/reviews"
SOURCE = b"Proposed payment: INR 1200."
AMBIGUOUS = b"Proposed payment may be INR 1300 or 1400. Fictional private review."


def settings(ledger, **extra):
    return {"KAVACH_PROFILE": "high-assurance", "KAVACH_REVOCATION_DB": str(ledger.path), **extra}


def auth(key, ledger, *capabilities, application="fixture-billing"):
    scope = Scope("fixture-tenant", "matter", "session", domain="banking", task="payment-summary",
                  actor=capabilities[0], capabilities=frozenset(capabilities), application=application)
    return {"Authorization": "Bearer " + issue_token(key, scope, revocations=ledger)}


def operator(*arguments):
    result = subprocess.run(
        [sys.executable, "-m", "kavach_prerouter.operator", *(str(arg) for arg in arguments)],
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def exists(database, table, identifier):
    with closing(sqlite3.connect(database)) as session:
        return session.execute(f"SELECT 1 FROM {table} WHERE identifier = ?", (identifier,)).fetchone() is not None


def file_rows(database, identifier):
    with closing(sqlite3.connect(database)) as session:
        return {kind for kind, in session.execute("SELECT kind FROM entries WHERE identifier = ?", (identifier,))}


def upload(api, headers, source=SOURCE):
    return api.post("/v1/files", headers=headers, data={"purpose": "user_data"},
                    files={"file": ("fixture.txt", source, "text/plain")})


def test_operator_restore_scrubs_only_tombstoned_original_and_review(tmp_path):
    archive, recovered = tmp_path / "archive", tmp_path / "recovered"
    old_key, new_key = tmp_path / "storage.key", tmp_path / "rotated.key"
    live_vault, live_reviews = tmp_path / "vault.db", tmp_path / "vault.reviews.sqlite"
    archived_vault, archived_reviews = archive / "vault.db", archive / "review.db"
    recovered_vault, recovered_reviews = recovered / "vault.db", recovered / "review.db"
    with closing(Revocations.initialize(tmp_path / "authority.sqlite")) as ledger, fixture_provider() as provider:
        with gateway(tmp_path, provider, extra_env=settings(ledger)) as (url, key, _), httpx.Client(
            base_url=url, trust_env=False,
        ) as api:
            submit = auth(key, ledger, "submit")
            reviewer = auth(key, ledger, "review", "reveal")
            remover = auth(key, ledger, "delete")
            reveal = auth(key, ledger, "reveal")
            held = upload(api, submit, AMBIGUOUS)
            assert held.status_code == 202
            review_id = held.json()["review_id"]
            review_path = f"{REVIEWS}/{review_id}"
            staged = api.put(review_path, headers=reviewer, json={"version": 1, "text": SOURCE.decode()})
            assert staged.status_code == 200
            approval = {name: staged.json()[name] for name in ("version", "sha256")}
            assert api.post(review_path + "/approve", headers=reviewer, json=approval).status_code == 200
            sent = api.post(review_path + "/dispatch", headers=submit, json=approval)
            assert sent.status_code == 200
            file_id = sent.json()["id"]
            file_path = f"/v1/files/{file_id}"
            assert api.get(file_path + "/content", headers=reveal).content == AMBIGUOUS
            assert api.get(review_path, headers=reviewer).json()["source"]["text"].encode() == AMBIGUOUS

            other = upload(api, submit)
            assert other.status_code == 200
            other_id = other.json()["id"]
            before = operator("vault-backup", "--db", live_vault, "--storage-key", old_key,
                              "--revocations", ledger.path, "--backup", archived_vault,
                              "--reviews", live_reviews, "--review-backup", archived_reviews)
            assert before["vault_rows"] == 4 and before["review_rows"] == 1
            provider.unavailable = True
            waiting = api.delete(file_path, headers=remover)
            assert waiting.status_code == 202
            assert waiting.json()["original"] == waiting.json()["review_snapshot"] == "purged"
            assert waiting.json()["backup_media"] == "unverified"
            assert api.get(review_path, headers=reviewer).status_code == 404
            assert file_rows(live_vault, file_id) == set()
            assert not exists(live_reviews, "reviews", review_id)

        operator("keygen", "--output", new_key)
        after = operator("vault-restore", "--db", recovered_vault, "--storage-key", new_key,
                         "--revocations", ledger.path, "--backup", archived_vault,
                         "--backup-key", old_key, "--reviews", recovered_reviews,
                         "--review-backup", archived_reviews)
        assert after["vault_rows"] == 2 and after["review_rows"] == 0
        assert file_rows(archived_vault, file_id) == {"file", "file_reference"}
        assert exists(archived_reviews, "reviews", review_id)
        assert file_rows(recovered_vault, file_id) == set()
        assert file_rows(recovered_vault, other_id) == {"file", "file_reference"}
        provider.unavailable = False
        config = settings(ledger, KAVACH_DB=str(recovered_vault), KAVACH_REVIEW_DB=str(recovered_reviews),
                          KAVACH_STORAGE_KEY_FILE=str(new_key))
        with gateway(tmp_path, provider, extra_env=config) as (url, _, _), httpx.Client(
            base_url=url, trust_env=False,
        ) as api:
            assert api.get(review_path, headers=reviewer).status_code == 404
            assert api.get(file_path + "/content", headers=reveal).status_code == 404
            assert api.get(f"/v1/files/{other_id}/content", headers=reveal).content == SOURCE
            retried = api.post(LIFECYCLE + "/sweep", headers=remover)
            assert retried.status_code == 200
            [receipt] = retried.json()["receipts"]
            assert receipt["id"] == file_id and receipt["deleted"] is True
            assert receipt["provider"] == "absent" and receipt["backup_media"] == "unverified"
            assert len(provider.files) == 1


def test_expired_hold_preserves_storage_and_release_enables_sweep(tmp_path):
    with closing(Revocations.initialize(tmp_path / "authority.sqlite")) as ledger, fixture_provider() as provider:
        with gateway(tmp_path, provider, ttl=4, extra_env=settings(ledger)) as (url, key, _), httpx.Client(
            base_url=url, trust_env=False,
        ) as api:
            submit = auth(key, ledger, "submit")
            remover = auth(key, ledger, "delete")
            control = auth(key, ledger, "operate")
            reveal = auth(key, ledger, "reveal")
            response = upload(api, submit)
            assert response.status_code == 200
            file_id = response.json()["id"]
            endpoint = f"{LIFECYCLE}/{file_id}"
            hold = api.put(endpoint + "/hold", headers=control, json={"hold": True})
            assert hold.status_code == 200 and hold.json()["hold"] is True
            time.sleep(max(0, hold.json()["retain_until"] + 1 - time.time()))
            assert api.get(f"/v1/files/{file_id}/content", headers=reveal).status_code == 404
            # A subsequent upload exercises expiry pruning inside the vault.
            assert upload(api, submit).status_code == 200
            assert exists(tmp_path / "vault.db", "entries", file_id)
            assert api.post(LIFECYCLE + "/sweep", headers=remover).json()["receipts"] == []
            assert len(provider.files) == 2
            assert api.put(endpoint + "/hold", headers=control, json={"hold": False}).status_code == 200
            [deleted] = api.post(LIFECYCLE + "/sweep", headers=remover).json()["receipts"]
            assert deleted["id"] == file_id and deleted["deleted"] is True
            assert len(provider.files) == 1 and not exists(tmp_path / "vault.db", "entries", file_id)


def test_unconfirmed_upload_stays_visible_to_operator_without_target_deletion(tmp_path):
    with closing(Revocations.initialize(tmp_path / "authority.sqlite")) as ledger, fixture_provider() as provider:
        with gateway(tmp_path, provider, extra_env=settings(ledger)) as (url, key, _), httpx.Client(
            base_url=url, trust_env=False,
        ) as api:
            provider.unavailable = True
            assert upload(api, auth(key, ledger, "submit")).status_code in (502, 503)
            provider.unavailable = False
            remover = auth(key, ledger, "delete")
            listed = api.get(LIFECYCLE, headers=remover)
            assert listed.status_code == 200
            [item] = listed.json()["receipts"]
            assert item["state"] == "upload_unconfirmed" and item["provider"] == "unconfirmed"
            assert api.get(LIFECYCLE, headers=auth(key, ledger, "delete", application="other")).json() == {"receipts": []}
            assert api.delete(f"/v1/files/{item['id']}", headers=remover).status_code == 409
            assert api.post(LIFECYCLE + "/sweep", headers=remover).json()["receipts"] == []
            assert [req["method"] for req in provider.requests] == ["POST"]


def test_upload_publication_and_parallel_delete_are_serialized(tmp_path, monkeypatch):
    with closing(Revocations.initialize(tmp_path / "authority.sqlite")) as ledger, fixture_provider() as provider:
        key = create_keys(tmp_path)
        for name, value in settings(
            ledger, KAVACH_GATEWAY_SIGNING_KEY_FILE=str(tmp_path / "signing.key"),
            KAVACH_STORAGE_KEY_FILE=str(tmp_path / "storage.key"), KAVACH_LOCAL_URL=provider.url,
            KAVACH_DB=str(tmp_path / "vault.db"), KAVACH_MODELS="kavach-echo",
        ).items():
            monkeypatch.setenv(name, value)
        storing, release_store = Event(), Event()
        stored_file = Vault.put_file

        def pause_store(self, *args, **kwargs):
            result = stored_file(self, *args, **kwargs)
            storing.set()
            if not release_store.wait(timeout=5):
                raise TimeoutError("fixture did not release the durable store")
            return result

        monkeypatch.setattr(Vault, "put_file", pause_store)
        send = Sender.request

        async def exercise():
            deleting, release_delete = asyncio.Event(), asyncio.Event()

            async def pause_delete(self, scope, method, path, **kwargs):
                if method == "DELETE":
                    deleting.set()
                    await release_delete.wait()
                return await send(self, scope, method, path, **kwargs)

            monkeypatch.setattr(Sender, "request", pause_delete)
            app = create_app()
            async with app.router.lifespan_context(app), httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://fixture.local",
            ) as api:
                submit = auth(key, ledger, "submit")
                delete = auth(key, ledger, "delete")
                pending = asyncio.create_task(api.post(
                    "/v1/files", headers=submit, data={"purpose": "user_data"},
                    files={"file": ("fixture.txt", SOURCE, "text/plain")},
                ))
                try:
                    assert await asyncio.to_thread(storing.wait, 4)
                    [item] = (await api.get(LIFECYCLE, headers=delete)).json()["receipts"]
                    path = f"/v1/files/{item['id']}"
                    assert item["state"] == "upload_unconfirmed"
                    assert (await api.get(path + "/content", headers=auth(key, ledger, "reveal"))).status_code == 404
                    assert (await api.delete(path, headers=delete)).status_code == 409
                finally:
                    release_store.set()
                    upload_result = await pending
                assert upload_result.status_code == 200
                first = asyncio.create_task(api.delete(path, headers=delete))
                await asyncio.wait_for(deleting.wait(), timeout=4)
                second = asyncio.create_task(api.delete(path, headers=delete))
                try:
                    await asyncio.wait_for(asyncio.shield(second), timeout=0.2)
                except TimeoutError:
                    pass
                finally:
                    release_delete.set()
                result, concurrent = await asyncio.gather(first, second)
                assert result.status_code == 200 and result.json()["deleted"] is True
                assert concurrent.status_code in (200, 202, 409)
                assert [req["method"] for req in provider.requests] == ["POST", "DELETE"]

        asyncio.run(exercise())


def test_provider_route_not_found_does_not_acknowledge_deletion(tmp_path, monkeypatch):
    with closing(Revocations.initialize(tmp_path / "authority.sqlite")) as ledger, fixture_provider() as provider:
        key = create_keys(tmp_path)
        for name, value in settings(
            ledger, KAVACH_GATEWAY_SIGNING_KEY_FILE=str(tmp_path / "signing.key"),
            KAVACH_STORAGE_KEY_FILE=str(tmp_path / "storage.key"), KAVACH_LOCAL_URL=provider.url,
            KAVACH_DB=str(tmp_path / "vault.db"), KAVACH_MODELS="kavach-echo",
        ).items():
            monkeypatch.setenv(name, value)
        send = Sender.request
        provider_reply = {"error": {"code": "route_not_found"}}

        async def unconfirmed_delete(self, scope, method, path, **kwargs):
            if method == "DELETE":
                return httpx.Response(404, json=provider_reply)
            return await send(self, scope, method, path, **kwargs)

        monkeypatch.setattr(Sender, "request", unconfirmed_delete)

        async def exercise():
            app = create_app()
            async with app.router.lifespan_context(app), httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://fixture.local",
            ) as api:
                response = await api.post(
                    "/v1/files", headers=auth(key, ledger, "submit"), data={"purpose": "user_data"},
                    files={"file": ("fixture.txt", SOURCE, "text/plain")},
                )
                assert response.status_code == 200
                endpoint = f"/v1/files/{response.json()['id']}"
                remover = auth(key, ledger, "delete")
                blocked = await api.delete(endpoint, headers=remover)
                assert blocked.status_code == 202 and blocked.json()["provider"] == "pending"
                assert len(provider.files) == 1
                # Observe the provider-specific object absence on a retry.
                provider.files.clear()
                provider_reply["error"]["code"] = "file_not_found"
                retried = await api.delete(endpoint, headers=remover)
                assert retried.status_code == 200 and retried.json()["provider"] == "absent"

        asyncio.run(exercise())


def test_lifecycle_schema_upgrade_preserves_revocations_and_fails_closed_on_loss(tmp_path):
    path = tmp_path / "authority.sqlite"
    with closing(Revocations.initialize(path)) as authority:
        authority.revoke("removed-fixture-actor")
    with closing(sqlite3.connect(path)) as database, database:
        database.execute("DROP TABLE file_lifecycle")
        database.execute("PRAGMA user_version = 2")

    with closing(Revocations(path)) as upgraded:
        with pytest.raises(GatewayError, match="credential_revoked"):
            upgraded.assert_active(upgraded.realm, "removed-fixture-actor")
        with upgraded.file_authority() as database:
            assert database.execute("PRAGMA user_version").fetchone() == (3,)
            assert database.execute("SELECT count(*) FROM file_lifecycle").fetchone() == (0,)

    with closing(sqlite3.connect(path)) as database, database:
        database.execute("DROP TABLE file_lifecycle")
    with pytest.raises(GatewayError, match="revocations_unavailable"):
        Revocations(path)
