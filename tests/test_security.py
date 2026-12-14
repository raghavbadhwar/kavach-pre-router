"""Unit and real-loopback checks for the authenticated vault and sender."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
import json
import stat

import pytest

from evaluation.maskflow_smoke import synthetic_identifiers
from kavach_prerouter import security
from kavach_prerouter.adviser import EXTERNAL_DECIDER_MODEL, QUESTIONS
from kavach_prerouter.errors import GatewayError
from kavach_prerouter.security import Scope, Sender, Vault, authenticate, issue_token


KEY = bytes(range(32))
ALICE = Scope("tenant-a", "tender-8412", "shared-conversation")
BOB = Scope("tenant-b", "tender-8412", "shared-conversation")
CLOUD = replace(ALICE, policy="CLOUD_ALLOWED", adviser=True, synthetic=True)


def test_bearer_authenticates_scoped_policy():
    token = issue_token(KEY, CLOUD)
    assert authenticate(KEY, f"Bearer {token}") == CLOUD
    broken = token[: -len(token.split(".")[-1])] + "A" * 43
    with pytest.raises(GatewayError):
        authenticate(KEY, f"Bearer {broken}")
    with pytest.raises(GatewayError):
        authenticate(KEY, None)


def test_expired_and_unknown_policy_credentials_are_denied(monkeypatch):
    monkeypatch.setattr(security.time, "time", lambda: 9000)
    token = issue_token(KEY, ALICE, ttl=2)
    monkeypatch.setattr(security.time, "time", lambda: 9002)
    with pytest.raises(GatewayError):
        authenticate(KEY, f"Bearer {token}")
    with pytest.raises(GatewayError):
        issue_token(KEY, replace(ALICE, policy="UNKNOWN"))


def test_masked_identifiers_round_trip_without_double_masking(tmp_path):
    identifiers = synthetic_identifiers()
    email = "accounts+demo@example.invalid"
    aadhaar, gstin, pan = (identifiers[name] for name in ("AADHAAR", "GSTIN", "PAN"))
    raw = f"Bids: {gstin}, {pan}; Aadhaar ({aadhaar}); contact {email}; repeat {pan}. Ref 001234567891."
    vault = Vault(tmp_path / "vault.db", KEY)
    masked = vault.mask(ALICE, raw)
    assert masked.count("<KAVACH_") == 5
    assert all(value not in masked for value in (*identifiers.values(), email))
    assert "Ref 001234567891." in masked
    assert vault.restore(ALICE, masked) == raw
    with pytest.raises(GatewayError):
        vault.mask(ALICE, masked)


@pytest.mark.parametrize("separator", [" ", ": "])
def test_valid_gstin_covers_embedded_pan_with_or_without_label_colon(tmp_path, separator):
    vault = Vault(tmp_path / "vault.db", KEY)
    gstin = synthetic_identifiers()["GSTIN"]
    prefix = f"Fictional reconciliation memo for GSTIN{separator}"
    raw = f"{prefix}{gstin}. Send questions to reconcile+demo@example.invalid."

    protected = vault.mask(ALICE, raw)

    assert security.TOKEN.sub("<token>", protected) == f"{prefix}<token>. Send questions to <token>."
    assert len(set(security.TOKEN.findall(protected))) == 2
    assert vault.restore(ALICE, protected) == raw


def test_invalid_gstin_checksum_preserves_valid_embedded_pan_mask(tmp_path):
    vault = Vault(tmp_path / "vault.db", KEY)
    gstin = synthetic_identifiers()["GSTIN"]
    invalid_gstin = gstin[:-1] + ("A" if gstin[-1] != "A" else "B")
    raw = f"Fictional reconciliation memo for GSTIN {invalid_gstin}."

    protected = vault.mask(ALICE, raw)

    assert security.TOKEN.sub("<token>", protected) == (
        f"Fictional reconciliation memo for GSTIN {invalid_gstin[:2]}<token>{invalid_gstin[12:]}."
    )
    assert vault.restore(ALICE, protected) == raw


def trace_vault_queries(monkeypatch, vault):
    queries = []
    original_connection = vault._connection

    @contextmanager
    def traced_connection(**options):
        with original_connection(**options) as connection:
            connection.set_trace_callback(queries.append)
            yield connection

    monkeypatch.setattr(vault, "_connection", traced_connection)
    return queries


@pytest.mark.parametrize("previously_masked", [False, True])
def test_repeated_mask_uses_one_authenticated_batch(tmp_path, monkeypatch, previously_masked):
    vault = Vault(tmp_path / "vault.db", KEY)
    raw = "Desk: tenders@example.invalid; Backup: bid@example.invalid. " * 4
    original = vault.mask(ALICE, raw) if previously_masked else None
    queries = trace_vault_queries(monkeypatch, vault)

    masked = vault.mask(ALICE, raw)
    assert sum(query.startswith("SELECT") and "FROM entries" in query for query in queries) == 1
    assert masked.count("<KAVACH_") == 8
    assert len(set(security.TOKEN.findall(masked))) == 2
    assert vault.restore(ALICE, masked) == raw
    if previously_masked:
        assert masked == original


def test_repeated_restore_reads_each_unique_token_again_per_call(tmp_path, monkeypatch):
    vault = Vault(tmp_path / "vault.db", KEY)
    raw = "Desk: tenders@example.invalid; Backup: bid@example.invalid. " * 4
    masked = vault.mask(ALICE, raw)
    queries = trace_vault_queries(monkeypatch, vault)

    for _ in range(2):
        queries.clear()
        assert vault.restore(ALICE, masked) == raw
        assert sum(query.startswith("SELECT") and "FROM entries" in query for query in queries) == 1
    with pytest.raises(GatewayError):
        vault.restore(BOB, masked)


def test_vault_batches_keep_scope_and_expiry_across_batch_boundary(tmp_path, monkeypatch):
    clock = [2000]
    monkeypatch.setattr(security.time, "time", lambda: clock[0])
    path = tmp_path / "vault.db"
    vault = Vault(path, KEY, ttl=10)
    values = [f"File contact: bench-{index:03d}@example.invalid." for index in range(130)]
    raw = " ".join(values)
    masked = vault.mask(ALICE, raw)
    assert len(set(security.TOKEN.findall(masked))) == 130
    assert "example.invalid" not in masked
    clock[0] += 5
    assert vault.mask(ALICE, " ".join(values[:-1])) in masked
    clock[0] += 5
    reopened = Vault(path, KEY, ttl=10)
    for scope in (ALICE, BOB):
        with pytest.raises(GatewayError, match="invalid_vault_token"):
            reopened.restore(scope, masked)


def test_reopening_vault_keeps_scope_matched_mappings_and_encrypts_rows(tmp_path):
    path = tmp_path / "vault.db"
    raw = "contracts@example.invalid"
    vault = Vault(path, KEY)
    token = vault.mask(ALICE, raw)
    document = {"name": raw, "original": "Y29udHJhY3RzQGV4YW1wbGUuaW52YWxpZA=="}
    file_id = vault.put_file(ALICE, document)
    reopened = Vault(path, KEY)
    assert reopened.restore(ALICE, token) == raw
    assert reopened.mask(ALICE, raw) == token
    assert reopened.get_file(ALICE, file_id) == document
    with pytest.raises(GatewayError):
        reopened.get_file(BOB, file_id)
    with pytest.raises(GatewayError):
        reopened.restore(BOB, token)
    with pytest.raises(GatewayError):
        Vault(path, bytes(reversed(KEY)))
    for file in tmp_path.glob("vault.db*"):
        stored = file.read_bytes()
        assert raw.encode() not in stored
        assert document["original"].encode() not in stored
        assert KEY not in stored
        assert stat.S_IMODE(file.stat().st_mode) == 0o600


def test_concurrent_same_scope_deduplicates_and_shared_label_isolated(tmp_path):
    path = tmp_path / "vault.db"
    vault = Vault(path, KEY)
    raw = "teams@example.invalid"
    scopes = [ALICE, BOB] * 8
    with ThreadPoolExecutor(max_workers=8) as executor:
        tokens = list(executor.map(lambda scope: vault.mask(scope, raw), scopes))
    assert len(set(tokens[::2])) == len(set(tokens[1::2])) == 1
    assert tokens[0] != tokens[1]
    with pytest.raises(GatewayError):
        vault.restore(ALICE, tokens[1])


def test_expiry_denies_restoration_and_rebinding_uses_new_token(tmp_path, monkeypatch):
    monkeypatch.setattr(security.time, "time", lambda: 9000)
    vault = Vault(tmp_path / "vault.db", KEY, ttl=1)
    raw = "contracts@example.invalid"
    token = vault.mask(ALICE, raw)
    file_id = vault.put_file(ALICE, {"name": raw})
    monkeypatch.setattr(security.time, "time", lambda: 9001)
    with pytest.raises(GatewayError):
        vault.restore(ALICE, token)
    with pytest.raises(GatewayError):
        vault.get_file(ALICE, file_id)
    assert vault.mask(ALICE, raw) != token


def test_reuse_renews_token_after_original_expiry_and_clock_rollback(tmp_path, monkeypatch):
    path = tmp_path / "vault.db"
    clock = [9000]
    monkeypatch.setattr(security.time, "time", lambda: clock[0])
    vault = Vault(path, KEY, ttl=10)
    raw = "contracts@example.invalid"
    token = vault.mask(ALICE, raw)
    clock[0] = 9009
    assert vault.mask(ALICE, raw) == token
    clock[0] = 9008
    assert vault.mask(ALICE, raw) == token
    clock[0] = 9018
    assert Vault(path, KEY, ttl=10).restore(ALICE, token) == raw
    clock[0] = 9019
    with pytest.raises(GatewayError):
        vault.restore(ALICE, token)


def test_file_insert_and_reference_renew_dependencies_only(tmp_path, monkeypatch):
    path = tmp_path / "vault.db"
    clock = [9000]
    monkeypatch.setattr(security.time, "time", lambda: clock[0])
    vault = Vault(path, KEY, ttl=10)
    raw = "contacts@example.invalid and tenders@example.invalid"
    protected = vault.mask(ALICE, raw)
    record = {"name": "Tender", "original": raw}
    clock[0] = 9005
    file_id = vault.put_file(ALICE, record, protected_text=protected)
    clock[0] = 9014
    reopened = Vault(path, KEY, ttl=10)
    assert reopened.restore(ALICE, protected) == raw
    assert reopened.get_file(ALICE, file_id, renew_tokens=True) == record
    clock[0] = 9015
    with pytest.raises(GatewayError):
        reopened.get_file(ALICE, file_id, renew_tokens=True)
    clock[0] = 9023
    assert reopened.restore(ALICE, protected) == raw
    clock[0] = 9024
    with pytest.raises(GatewayError):
        reopened.restore(ALICE, protected)


def test_failed_file_insert_rolls_back_partial_dependency_renewal(tmp_path, monkeypatch):
    clock = [9000]
    monkeypatch.setattr(security.time, "time", lambda: clock[0])
    vault = Vault(tmp_path / "vault.db", KEY, ttl=10)
    token = vault.mask(ALICE, "contracts@example.invalid")
    foreign_token = vault.mask(BOB, "contracts@example.invalid")
    clock[0] = 9005
    with pytest.raises(GatewayError) as error:
        vault.put_file(ALICE, {"name": "Tender"}, protected_text=f"{token} {foreign_token}")
    assert error.value.code == "invalid_vault_token"
    clock[0] = 9010
    with pytest.raises(GatewayError):
        vault.restore(ALICE, token)


def test_local_file_read_leaves_expiry_unchanged(tmp_path, monkeypatch):
    clock = [9000]
    monkeypatch.setattr(security.time, "time", lambda: clock[0])
    vault = Vault(tmp_path / "vault.db", KEY, ttl=10)
    protected = vault.mask(ALICE, "contacts@example.invalid")
    record = {"name": "Tender"}
    file_id = vault.put_file(ALICE, record, protected_text=protected)
    clock[0] = 9009
    assert vault.get_file(ALICE, file_id) == record
    clock[0] = 9010
    with pytest.raises(GatewayError):
        vault.restore(ALICE, protected)


@contextmanager
def listener(*, redirect=None, cookies=None):
    attempts = []

    class Provider(BaseHTTPRequestHandler):
        def do_POST(self):
            payload = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            attempts.append((self.path, payload))
            self.send_response(307 if redirect else 200)
            if redirect:
                self.send_header("Location", redirect)
            if cookies is not None:
                cookies.append(self.headers.get("Cookie"))
                self.send_header("Set-Cookie", "provider-session=synthetic-local-session; Path=/")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *_args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Provider) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", attempts
        finally:
            server.shutdown()
            worker.join()


def test_denied_scope_and_redirect_never_reach_the_second_listener():
    async def check(local, external):
        sender = Sender(local, external_url=external)
        try:
            with pytest.raises(GatewayError):
                await sender.request(ALICE, "POST", "/v1/decisions", backend="synthetic-external", json={})
            with pytest.raises(GatewayError):
                await sender.request(replace(ALICE, policy="UNKNOWN"), "POST", "/v1/chat/completions", json={})
            with pytest.raises(GatewayError):
                await sender.request(ALICE, "POST", "/v1/chat/completions", json={"sample": True})
        finally:
            await sender.aclose()

    with listener() as (external, external_attempts):
        with listener(redirect=f"{external}/v1/decisions") as (local, local_attempts):
            asyncio.run(check(local, external))
        assert [(path, json.loads(body)) for path, body in local_attempts] == [
            ("/v1/chat/completions", {"sample": True})
        ]
        assert external_attempts == []


@pytest.mark.parametrize("origin", [
    "https://example.invalid",
    "http://localhost:9000",
    "http://127.0.0.1:9000/custom",
])
def test_sender_rejects_unconfigured_origin_shapes(origin):
    with pytest.raises(GatewayError):
        Sender(origin)


def test_local_and_simulated_external_addresses_must_be_distinct():
    with pytest.raises(GatewayError):
        Sender("http://127.0.0.1:9000", external_url="http://127.0.0.1:9000/")


def test_provider_cookies_are_not_reused_across_request_scopes():
    async def check(local):
        sender = Sender(local)
        try:
            for scope in (ALICE, BOB):
                await sender.request(scope, "POST", "/v1/chat/completions", json={})
        finally:
            await sender.aclose()

    cookies = []
    with listener(cookies=cookies) as (local, _):
        asyncio.run(check(local))
    assert cookies == [None, None]


def test_only_closed_synthetic_projection_reaches_external_listener():
    projection = {"evidence": [{"id": "E1", "status": "exception", "unit": "rupees"}],
                  "issueCount": 1, "omitted": 0}
    permitted = {"model": EXTERNAL_DECIDER_MODEL, "state": projection, "questions": QUESTIONS}
    unchecked = {**permitted, "state": {**projection, "reviewer": "owner@example.invalid"}}

    async def check(local, external):
        sender = Sender(local, external_url=external)
        try:
            for _ in range(2):
                with pytest.raises(GatewayError):
                    await sender.request(ALICE, "POST", "/v1/chat/completions", json={})
            for scope, payload in ((replace(CLOUD, synthetic=False), permitted), (CLOUD, unchecked)):
                with pytest.raises(GatewayError):
                    await sender.request(scope, "POST", "/v1/decisions", backend="synthetic-external", json=payload)
            response = await sender.request(CLOUD, "POST", "/v1/decisions", backend="synthetic-external", json=permitted)
            assert response.status_code == 200
        finally:
            await sender.aclose()

    with listener() as (external, external_attempts):
        with listener() as (unavailable_local, local_attempts):
            pass
        asyncio.run(check(unavailable_local, external))
    assert local_attempts == []
    assert [(path, json.loads(body)) for path, body in external_attempts] == [("/v1/decisions", permitted)]


@pytest.mark.parametrize("count", [1, 128, 129, 257])
def test_bulk_text_operations_are_bounded_and_scoped(tmp_path, monkeypatch, count):
    vault = Vault(tmp_path / "vault", KEY)
    raw = " ".join(f"contact-{i}@example.invalid" for i in range(count))
    plan = security.analyze_text(raw)
    queries = trace_vault_queries(monkeypatch, vault)
    masked = None

    def verify_batches():
        assert sum("SELECT" in q and "FROM entries" in q for q in queries) == (count+127)//128
        queries.clear()

    for _ in range(2):
        result = vault.apply_plan(ALICE, plan, release_id="one")
        verify_batches()
        assert not masked or result == masked
        masked = result
    tokens = security.TOKEN.findall(masked)
    assert len(set(tokens)) == count
    vault.validate_tokens(ALICE, masked, release_id="one")
    verify_batches()
    assert vault.restore(ALICE, masked, release_id="one") == raw
    verify_batches()
    assert vault.token_categories(ALICE, "one", tokens, len) == dict(zip(tokens, map(len, raw.split())))
    verify_batches()
    for actor, release in [(BOB, "one"), (ALICE, "two")]:
        with pytest.raises(GatewayError, match="invalid_vault_token"):
            vault.validate_tokens(actor, masked, release_id=release)
    assert vault.apply_plan(BOB, plan, release_id="one") != masked


def test_corrupt_last_text_batch_rolls_back_all_renewals(tmp_path, monkeypatch):
    monkeypatch.setattr(security, "_now", lambda: 100)
    vault = Vault(tmp_path / "vault", KEY, ttl=10)
    raw = " ".join(f"fixture-{i}@example.invalid" for i in range(130))
    masked = vault.mask(ALICE, raw)
    tokens = security.TOKEN.findall(masked)
    assert len(tokens) == 130
    with vault._connection(write=True) as db:
        db.execute("UPDATE entries SET ciphertext=? WHERE identifier=?", (b"corrupt", tokens[-1]))
    monkeypatch.setattr(security, "_now", lambda: 105)
    with pytest.raises(GatewayError, match="vault_unavailable"):
        vault.mask(ALICE, raw)
    monkeypatch.setattr(security, "_now", lambda: 111)
    with pytest.raises(GatewayError, match="invalid_vault_token"):
        vault.restore(ALICE, tokens[0])
