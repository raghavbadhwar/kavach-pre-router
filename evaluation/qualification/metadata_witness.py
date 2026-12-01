"""Verify the signed stage and bind public paired-field observations to their trace."""

import argparse
import json
from pathlib import Path

from evaluation.capture_environment import sha256
from evaluation.qualification.deployment import read_deployment, verify_packaged_deployment
from evaluation.qualification.pack import verify_tree
from evaluation.qualification.score import proved_metadata


def deployment_for(stage, fingerprint):
    bundle = stage / "extracted"
    proxy = stage / "proxy-root"
    return read_deployment(bundle / "source", bundle / "assets/deployment.json", fingerprint,
                           proxy if proxy.exists() else None)


def verify_stage(stage, public_key, trust, fingerprint):
    deployment = deployment_for(stage, fingerprint)
    bundle = stage / "extracted"
    manifest = verify_tree(bundle, public_key, trust)
    if manifest["candidate_commit"] != deployment.record["candidate_commit"]:
        raise ValueError("The private installation and signed candidate commits differ.")
    verify_packaged_deployment({item["path"]: item["sha256"] for item in manifest["artifacts"]}, deployment)
    return {"manifest_sha256": sha256(bundle / "manifest.json"),
            "signature_sha256": sha256(bundle / "manifest.sig"), "public_key_sha256": trust,
            "artifact_count": len(manifest["artifacts"]), "deployment": deployment.evidence()}


def bind(stage, fingerprint, raw, trace, output):
    deployment = deployment_for(stage, fingerprint)
    source = deployment.record["gateway_source_sha256"]
    observation = json.loads(raw.read_bytes())
    audit = json.loads(trace.read_bytes())
    isolation = audit["isolation"]
    if (audit["phase"] != "metadata-counterfactuals" or audit["child_status"] != 0
            or audit["non_loopback_attempts"] != 0 or audit["unresolved_destinations"] != 0
            or audit["traced_processes_and_threads"] < deployment.workers
            or isolation != {"separate_network_namespace": True, "interfaces": ["lo"], "default_routes": 0}
            or any(not row["loopback"] for row in audit["destinations"])
            or not audit["destinations"]):
        raise ValueError("Paired fields require a successful traced run in the disconnected namespace.")
    if deployment.record["launcher"] == "leastconn" and not audit["executables"].get("haproxy"):
        raise ValueError("The selected HAProxy front door was missing from the trace.")
    proved = {(task, field) for task, field, _ in proved_metadata(observation, source)}
    if proved != {("payment-summary", "monthly_income"), ("filing-status", "deadline_date"),
                  ("reminder", "duration_minutes")}:
        raise ValueError("Paired fields did not prove all three metadata counterfactuals.")
    result = {**observation, "deployment_sha256": fingerprint, "traced_egress_sha256": sha256(trace)}
    with output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    verify = commands.add_parser("verify")
    verify.add_argument("stage", type=Path)
    verify.add_argument("public_key", type=Path)
    verify.add_argument("trust")
    verify.add_argument("fingerprint")
    witness = commands.add_parser("bind")
    witness.add_argument("stage", type=Path)
    witness.add_argument("fingerprint")
    for name in ("raw", "trace", "output"):
        witness.add_argument(name, type=Path)
    args = vars(parser.parse_args())
    try:
        if args.pop("action") == "verify":
            print(json.dumps(verify_stage(**args), indent=2, sort_keys=True))
        else:
            bind(**args)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()
