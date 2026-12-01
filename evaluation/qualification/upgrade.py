"""Interrupt a real historical vault migration and verify both binaries over HTTP."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory

import httpx

from evaluation.harness import ROOT, TENDER, create_keys, service, unused_port
from evaluation.qualification.deployment import from_environment, gateway_launch, observed_workers
from evaluation.qualification.qualified_gateway import qualified_gateway
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.security import Scope, Revocations, authenticate, issue_token


@contextmanager
def server(source, state, provider):
    port = unused_port()
    url = f"http://127.0.0.1:{port}"
    env = {**os.environ, "KAVACH_PROFILE": "structural", "KAVACH_DB": str(state / "vault.db"),
           "KAVACH_GATEWAY_SIGNING_KEY_FILE": str(state / "signing.key"),
           "KAVACH_STORAGE_KEY_FILE": str(state / "storage.key"), "KAVACH_MODELS": "kavach-echo",
           "KAVACH_LOCAL_URL": provider.url}
    env.pop("PYTHONPATH", None)
    deployment = from_environment(source) if source == ROOT else None
    command, env = gateway_launch(source, port, env, deployment)
    log = state / "migration-service.log"
    offset = log.stat().st_size if log.exists() else 0
    with service(command, source, env, url, "/readyz", log) as process:
        if deployment:
            observed_workers(log, process, deployment, offset=offset)
        yield url


def chat(client, url, token, text):
    return client.post(url + "/v1/chat/completions", headers={"Authorization": "Bearer " + token}, json={
        "model": "kavach-echo", "messages": [{"role": "user", "content": text}],
    })


INTERRUPT = """
import os, signal, sqlite3, sys
from pathlib import Path
from kavach_prerouter.security import Vault
original = sqlite3.connect
def connect(*args, **kwargs):
    db = original(*args, **kwargs)
    def interrupt(sql):
        if sql.startswith("INSERT OR REPLACE INTO vault_material"):
            os.kill(os.getpid(), signal.SIGKILL)
    db.set_trace_callback(interrupt)
    return db
sqlite3.connect = connect
state = Path(sys.argv[1])
Vault(state / "vault.db", bytes.fromhex((state / "storage.key").read_text().strip()))
"""


def run(baseline):
    baseline = baseline.resolve()
    if not (baseline / "kavach_prerouter/security.py").is_file() or (baseline / "kavach_prerouter/revocations.py").exists():
        raise ValueError("Supply the historical 20cda8f source directory")
    with TemporaryDirectory() as tmp, fixture_provider() as provider, httpx.Client(trust_env=False) as client:
        state = Path(tmp) / "current"
        state.mkdir()
        old_key = create_keys(state)
        old_token = issue_token(old_key, Scope("old-tenant", "matter", "session"))
        def readback(source, state_path, auth):
            with server(source, state_path, provider) as url:
                response = chat(client, url, auth, TENDER)
                response.raise_for_status()
                assert response.json()["choices"][0]["message"]["content"] == TENDER
                return json.loads(provider.requests[-1]["body"])["messages"][0]["content"]

        first = readback(baseline, state, old_token)
        backup = Path(tmp) / "before-upgrade"
        shutil.copytree(state, backup)
        interrupted = subprocess.run([sys.executable, "-c", INTERRUPT, str(state)], cwd=ROOT, check=False)
        assert interrupted.returncode == -signal.SIGKILL
        assert readback(baseline, state, old_token) == first
        assert readback(ROOT, state, old_token) == first

        with qualified_gateway(state, provider) as (url, credential, _):
            token = credential("banking", "payment-summary", "caseworker", {"submit"})
            ledger = Revocations(state / "revocations.db")
            scope = authenticate(old_key, "Bearer " + token, ledger)
            assert chat(client, url, token, "Proposed payment: INR 3600.").status_code == 200
            ledger.revoke(scope.jti)
            before = len(provider.requests)
            assert chat(client, url, token, "Proposed payment: INR 3600.").status_code == 401
            assert len(provider.requests) == before

        # Roll back using the historical binary and the pre-upgrade database in
        # a separate directory. A new rollback signing key invalidates all
        # previously issued bearer tokens without changing the storage key.
        (backup / "signing.key").unlink()
        rollback_key = create_keys(backup)
        with server(baseline, backup, provider) as url:
            before = len(provider.requests)
            for retired in (old_token, token):
                assert chat(client, url, retired, TENDER).status_code == 401
            assert len(provider.requests) == before
            operator = issue_token(rollback_key, Scope("old-tenant", "matter", "session"))
            assert chat(client, url, operator, TENDER).status_code == 200
            assert json.loads(provider.requests[-1]["body"])["messages"][0]["content"] == first
        with qualified_gateway(state, provider) as (url, _, _):
            assert chat(client, url, token, "Proposed payment: INR 3600.").status_code == 401
    return {"baseline": "20cda8f", "migration_interrupted_by": "SIGKILL",
            "old_binary_after_interruption": "same encrypted mappings and exact echo",
            "new_binary_after_retry": "same encrypted mappings and exact echo",
            "old_binary_rollback": "clean pre-upgrade snapshot, new signing key, verified legacy mappings",
            "retired_legacy_and_revoked_qualified_credentials_accepted": 0,
            "revoked_credential_after_qualified_restart": "denied"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    evidence = json.dumps(run(args.baseline), indent=2) + "\n"
    if args.output:
        args.output.write_text(evidence)
    else:
        print(evidence, end="")
