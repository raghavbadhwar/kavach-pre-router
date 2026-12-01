"""Replay the fictional tender through real loopback processes."""

import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from evaluation.harness import CONTROL, TENDER, gateway, require_protected, sdk, service, unused_port
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.security import Scope, issue_token


def round_trip(url, key, local, external):
    scope = Scope("fixture-tenant", "fixture-8412", "fictional-demo")
    with sdk(url, issue_token(key, scope)) as api:
        response = api.chat.completions.create(
            model="kavach-echo", messages=[{"role": "user", "content": TENDER}])
    restored = response.choices[0].message.content
    assert restored == TENDER
    assert len(local.requests) == 1 and not external.requests
    raw = local.requests[0]["body"]
    require_protected(raw)
    assert CONTROL.encode() in raw
    return {
        "synthetic_only": True,
        "input": TENDER,
        "exact_provider_request_utf8": raw.decode("utf-8"),
        "restored": restored,
        "protected_identifiers_seen_upstream": 0,
        "neutral_reference_preserved": True,
        "local_requests": len(local.requests),
        "simulated_external_requests": len(external.requests),
    }


def verify_file_8412(client, mode, **input_options):
    response = client.post("/api/verify-dossier", json={
        "scenario": "tender-8412", "mode": mode, **input_options,
    })
    response.raise_for_status()
    body = response.json()
    checks = {check["id"]: check for check in body["checks"]}
    expected = {"TENDER_LIMIT": "9420", "TENDER_ALLOWED": "942000000", "TENDER_EXCESS": "178000000"}
    for name, amount in expected.items():
        assert checks[name]["computed"] == amount and checks[name]["citations"]
    assert checks["TENDER_EXCESS"]["status"] == "exception" and body["decision"]["disposition"] == "HOLD"
    return body, checks


def approve(client, matter, role):
    return client.post("/api/verify-dossier", json={
        "action": "approve", "matterId": matter, "role": role,
        "key": f"synthetic-8412-{role}",
    })


def paired_workbench(directory, workbench, gateway_url, local, external, node="node"):
    next_cli = workbench / "node_modules/next/dist/bin/next"
    if not next_cli.is_file() or not (workbench / ".next/BUILD_ID").is_file():
        raise RuntimeError("Install and build the workbench before running the paired demo.")
    port = unused_port()
    url = f"http://127.0.0.1:{port}"
    env = {
        **os.environ,
        "NEXT_TELEMETRY_DISABLED": "1",
        "KAVACH_GATEWAY_URL": gateway_url,
        "KAVACH_GATEWAY_MODEL": "kavach-echo",
        "KAVACH_GATEWAY_SIGNING_KEY_FILE": str(directory / "signing.key"),
        "KAVACH_ADVISER_MODE": "synthetic-external",
        "KAVACH_ANALYST_KEY": "synthetic-8412-analyst",
        "KAVACH_MANAGER_KEY": "synthetic-8412-manager",
    }
    command = [node, str(next_cli), "start", "--hostname", "127.0.0.1", "--port", str(port)]
    with service(command, workbench, env, url, "/", directory / "workbench.log"):
        with httpx.Client(base_url=url, trust_env=False, timeout=20) as client:
            first, checks = verify_file_8412(client, "ONPREM_ONLY")
            assert first["gateway"]["state"] == "restored"
            assert not external.requests
            require_protected(local.requests[-1]["body"])
            assert b"tender8412@example.invalid" not in local.requests[-1]["body"]

            assert approve(client, first["matterId"], "manager").status_code == 409
            analyst = approve(client, first["matterId"], "analyst")
            analyst.raise_for_status()
            manager = approve(client, first["matterId"], "manager")
            manager.raise_for_status()
            certificate = manager.json()["certificate"]
            assert certificate["algorithm"] == "SHA-256" and len(certificate["sha256"]) == 64
            assert [entry["role"] for entry in manager.json()["approvals"]] == ["analyst", "manager"]

            local.unavailable = True
            offline, offline_checks = verify_file_8412(client, "ONPREM_ONLY")
            assert offline["gateway"]["state"] == "unavailable"
            assert not external.requests and offline_checks == checks
            local.unavailable = False

            projected, _ = verify_file_8412(client, "CLOUD_ALLOWED")
            assert projected["adviser"]["state"] == "accepted"
            assert len(external.requests) == 1
            projection = external.requests[0]["body"]
            require_protected(projection)
            assert b"178000000" not in projection and b"tender8412" not in projection

            custom = client.post("/api/verify-dossier", json={
                "scenario": "custom", "mode": "CLOUD_ALLOWED", "custom": TENDER,
            })
            custom.raise_for_status()
            assert len(external.requests) == 1
            require_protected(local.requests[-1]["body"])

    return {
        "file": "8,412", "rate_basis_points": 9420, "allowed_rupees": 942000000,
        "excess_rupees": 178000000, "disposition": first["decision"]["disposition"],
        "evidence": checks["TENDER_EXCESS"]["citations"],
        "certificate_sha256": certificate["sha256"],
        "approvals": ["analyst", "manager"],
        "on_prem_external_calls": 0, "on_prem_outage_external_calls": 0,
        "custom_external_calls": 0,
        "allowed_projection_utf8": projection.decode("utf-8"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", type=Path, help="Built adjacent workbench feature checkout.")
    parser.add_argument("--capture", type=Path, help="Save JSON evidence from this fictional run.")
    parser.add_argument("--node", default="node", help="Node executable for a paired workbench replay.")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="kavach-demo-") as tmp, fixture_provider() as local, fixture_provider() as external:
        directory = Path(tmp)
        with gateway(directory, local, external) as (url, key, _):
            report = {"gateway": round_trip(url, key, local, external)}
            if args.workbench:
                report["workbench"] = paired_workbench(directory, args.workbench.resolve(), url, local, external, args.node)
    output = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    if args.capture:
        args.capture.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
