"""Prove the isolated workbench and scoped gateway together over loopback."""

import argparse
from base64 import urlsafe_b64encode
from contextlib import closing
from hashlib import sha256
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from evaluation.demo import verify_file_8412
from evaluation.harness import ROOT, create_keys, gateway, service, unused_port
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.revocations import Revocations


def run(root, workbench, node):
    gateway_dir = root / "gateway"
    gateway_dir.mkdir(mode=0o700)
    create_keys(gateway_dir)
    with closing(Revocations.initialize(gateway_dir / "ledger.sqlite")) as ledger:
        ledger_path = ledger.path
    token = root / "adviser.token"
    subprocess.run([
        sys.executable, "-m", "kavach_prerouter.operator", "issue",
        "--signing-key", str(gateway_dir / "signing.key"), "--revocations", str(ledger_path),
        "--tenant", "offline-test", "--matter", "workbench", "--session", "advice",
        "--domain", "banking", "--task", "payment-summary", "--actor", "workbench",
        "--application", "kavach-workbench", "--capability", "advise", "--output", str(token),
    ], cwd=ROOT, check=True, capture_output=True)
    state = root / "state"
    state.mkdir(mode=0o700)
    state_key = root / "state.key"
    with os.fdopen(os.open(state_key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as key:
        key.write(secrets.token_hex(32) + "\n")
    keys = {role: secrets.token_hex(32) for role in ("analyst", "manager")}
    people = {"analyst": "fixture-analyst", "manager": "fixture-manager"}
    other_manager_key = secrets.token_hex(32)
    roster = root / "approvals.json"

    def write_roster():
        updated = root / "approvals.next.json"
        entries = [{"identity": people[role], "role": role, "sha256": sha256(key.encode()).hexdigest()}
                   for role, key in keys.items()]
        entries.append({"identity": "other-manager", "role": "manager", "sha256": sha256(other_manager_key.encode()).hexdigest()})
        with os.fdopen(os.open(updated, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as handle:
            json.dump(entries, handle)
        updated.replace(roster)

    write_roster()
    port = unused_port()
    workbench_url = f"http://127.0.0.1:{port}"
    commands = [node, str(workbench / "node_modules/next/dist/bin/next"), "start",
                "--hostname", "127.0.0.1", "--port", str(port)]
    with fixture_provider() as local, fixture_provider() as external:
        env = {name: value for name, value in os.environ.items()
               if not name.startswith("KAVACH_") and name != "NODE_ENV"}
        env.update(
            NODE_ENV="production", NEXT_TELEMETRY_DISABLED="1", KAVACH_WORKBENCH_PROFILE="air-gapped",
            KAVACH_WORKBENCH_STATE_DIR=str(state), KAVACH_WORKBENCH_STATE_KEY_FILE=str(state_key),
            KAVACH_WORKBENCH_APPROVERS_FILE=str(roster),
            KAVACH_GATEWAY_ADVISER_TOKEN_FILE=str(token), KAVACH_ADVISER_MODE="local-structured",
            KAVACH_CODEX_DEMO="true", KAVACH_ZDR_APPROVED="true",
            KAVACH_ZDR_CHAT_URL=external.url + "/v1/chat/completions",
            KAVACH_ZDR_MODEL="fixture", KAVACH_ZDR_API_KEY="synthetic-only",
        )

        def approval(client, matter, role, supplied_key=None):
            return client.post("/api/verify-dossier", json={
                "action": "approve", "matterId": matter, "role": role,
                "key": keys[role] if supplied_key is None else supplied_key,
            })

        def review(client, action, role, supplied_key=None, **fields):
            return client.post("/api/verify-dossier", json={
                "action": action, "role": role, "key": supplied_key or keys[role], **fields,
            })

        with gateway(gateway_dir, local, external, extra_env={
            "KAVACH_PROFILE": "high-assurance", "KAVACH_REVOCATION_DB": str(ledger_path),
        }) as (gateway_url, _, _):
            env["KAVACH_GATEWAY_URL"] = gateway_url
            with httpx.Client(base_url=workbench_url, trust_env=False, timeout=30) as client:
                with service(commands, workbench, env, workbench_url, "/", root / "workbench.log"):
                    result, initial = verify_file_8412(client, "CLOUD_ALLOWED")
                    assert result["vaultProof"]["residencyMode"] == "ONPREM_ONLY"
                    assert result["gateway"] is None and result["adviser"]["state"] == "accepted", result["adviser"]
                    matter = result["matterId"]
                    assert approval(client, matter, "manager").status_code == 409
                    assert approval(client, matter, "analyst", "analyst-demo").status_code == 403
                    assert approval(client, matter, "analyst", keys["manager"]).status_code == 403
                    analyst = approval(client, matter, "analyst")
                    assert analyst.is_success
                    assert analyst.json()["certificate"] is None
                    revoked_key = keys["analyst"]
                    keys["analyst"] = secrets.token_hex(32)
                    write_roster()
                    assert approval(client, matter, "analyst", revoked_key).status_code == 403
                with service(commands, workbench, env, workbench_url, "/", root / "workbench.log"):
                    with httpx.Client(base_url=workbench_url, trust_env=False) as other_client:
                        assert approval(other_client, matter, "manager").status_code == 404
                    manager = approval(client, matter, "manager")
                    assert manager.status_code == 200
                    record = manager.json()
                    assert [item["role"] for item in record["approvals"]] == ["analyst", "manager"]
                    assert [item["identity"] for item in record["approvals"]] == list(people.values())
                    assert approval(client, matter, "manager").json() == record
                    assert len(record["certificate"]["sha256"]) == 64
                    handed, _ = verify_file_8412(client, "ONPREM_ONLY",
                                                 assignment={"key": keys["analyst"], "manager": people["manager"]})
                    handoff = handed["matterId"]
                    assert approval(client, handoff, "analyst").is_success
                with service(commands, workbench, env, workbench_url, "/", root / "workbench.log"), \
                        httpx.Client(base_url=workbench_url, trust_env=False, timeout=30) as fresh:
                    own = review(fresh, "queue", "manager").json()["matters"]
                    assert [(row["id"], row["state"]) for row in own] == [(handoff, "awaiting-manager")]
                    assert review(fresh, "queue", "manager", other_manager_key).json()["matters"] == []
                    assert review(fresh, "resume", "manager", other_manager_key, matterId=handoff).status_code == 404
                    assert approval(fresh, handoff, "manager", other_manager_key).status_code == 404
                    resumed = review(fresh, "resume", "manager", matterId=handoff)
                    assert resumed.is_success and b"tender8412@example.invalid" not in resumed.content
                    assert resumed.json()["approvals"][0]["identity"] == people["analyst"]
                    approved = approval(fresh, handoff, "manager")
                    assert approved.is_success and approved.json()["certificate"]["sha256"]
                    assert approval(fresh, handoff, "manager").json() == approved.json()
            assert len(local.requests) == 2 and not external.requests
            assert local.requests[0]["path"] == "/api/generate"
            capture = json.loads(local.requests[0]["body"])
            projection = json.loads(capture["prompt"])
            assert set(projection) == {"evidence", "issueCount", "omitted"}
            assert all(set(row) == {"id", "status", "unit"} and row["id"] == f"E{index}"
                       for index, row in enumerate(projection["evidence"], 1))
            assert b"tender8412@example.invalid" not in local.requests[0]["body"]
        with service(commands, workbench, env, workbench_url, "/", root / "workbench.log"), \
                httpx.Client(base_url=workbench_url, trust_env=False, timeout=30) as client:
            result, outage = verify_file_8412(client, "CLOUD_ALLOWED")
            assert result["adviser"]["state"] == "unavailable"
            assert {name: row.get("computed") for name, row in outage.items()} == {
                name: row.get("computed") for name, row in initial.items()
            }
        env["KAVACH_ADVISER_MODE"] = "synthetic-external"
        with service(commands, workbench, env, workbench_url, "/", root / "workbench.log"), \
                httpx.Client(base_url=workbench_url, trust_env=False, timeout=30) as client:
            result, _ = verify_file_8412(client, "CLOUD_ALLOWED")
            assert result["adviser"]["state"] == "disabled"
        issuer = Ed25519PrivateKey.generate()
        identity_config = root / "identity.json"
        with os.fdopen(os.open(identity_config, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as handle:
            json.dump({"issuer": "fixture-site", "publicKeyPem": issuer.public_key().public_bytes(
                Encoding.PEM, PublicFormat.SubjectPublicKeyInfo).decode()}, handle)
        env["KAVACH_WORKBENCH_IDENTITY_FILE"] = str(identity_config)

        def assertion(actor, *, audience="kavach-workbench", expired=False):
            now = int(time())
            claims = {"iss": "fixture-site", "aud": audience, "sub": actor,
                      "iat": now - 70, "exp": now - 1 if expired else now + 30}
            head = urlsafe_b64encode(b'{"alg":"EdDSA","typ":"JWT"}').rstrip(b"=")
            body = urlsafe_b64encode(json.dumps(claims, separators=(",", ":")).encode()).rstrip(b"=")
            unsigned = head + b"." + body
            return (unsigned + b"." + urlsafe_b64encode(issuer.sign(unsigned)).rstrip(b"=")).decode()

        with service(commands, workbench, env, workbench_url, "/", root / "workbench.log"), \
                httpx.Client(base_url=workbench_url, trust_env=False, timeout=30) as client:
            assert review(client, "queue", "manager").status_code == 403
            assert review(client, "queue", "manager", assertion(people["manager"], expired=True)).status_code == 403
            assert review(client, "queue", "manager", assertion(people["manager"], audience="other")).status_code == 403
            assert review(client, "queue", "manager", assertion(people["analyst"])).status_code == 403
            status = review(client, "resume", "manager", assertion(people["manager"]), matterId=handoff)
            assert status.is_success and status.json()["certificate"] == approved.json()["certificate"]
        assert len(local.requests) == 2 and not external.requests
    database = (state / "matters.sqlite").read_bytes()
    assert all(value not in database for value in (b"File #8,412", b"tender8412@example.invalid",
                                                     record["certificate"]["sha256"].encode()))
    return {
        "fixture": "Tender File #8,412", "cap_rupees": 942000000, "excess_rupees": 178000000,
        "scoped_advisory_requests": 2, "external_requests": 0, "persisted_approval": True,
        "duplicate_approval_same_fingerprint": True, "different_session_denied": True,
        "state_ciphertext": True, "outage_preserved_verification": True,
        "named_approvers_and_revocation": True, "synthetic_external_disabled": True,
        "assigned_cross_session_handoff": True,
        "offline_site_assertion_verified": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", type=Path, required=True)
    parser.add_argument("--node", default="node")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="kavach-paired-workbench-") as directory:
        result = run(Path(directory), args.workbench.resolve(), args.node)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
