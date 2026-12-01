"""Publish verified runtime files and explicitly released blind evidence separately."""

import argparse
import json
import shutil
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from evaluation.capture_environment import capture_fingerprint
from evaluation.qualification.model import DEFAULT_VARIANT, asset_records, digest
from evaluation.qualification.pack import BASELINE_REVISION, DEPLOYMENT, verify_archive
from evaluation.qualification.sbom import SBOM
from evaluation.qualification.sign import verify_signature


ARCHIVE = "kavach-qualification-linux-x86_64-cp312.tar.gz"
FINGERPRINT = "3f8a39bb0b3dd22965464f277aee87f2e48193206d3862e0f92003bf4505deff"
PHASES = ("install", "fixture", "review", "recovery", "upgrade")
OBSERVATIONS = ("fixture-observed.json", "review-observed.json", "recovery-test.txt", "upgrade-observed.json")


def read_json(path):
    return json.loads(path.read_bytes())


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


@contextmanager
def publication(destination):
    if destination.exists():
        raise ValueError("Use a new publication directory")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="kavach-publication-", dir=destination.parent) as temporary:
        ready = Path(temporary) / "ready"
        ready.mkdir(mode=0o700)
        yield ready
        if destination.exists():
            raise ValueError("The publication path became occupied")
        ready.rename(destination)


def checksums(directory):
    paths = sorted(path for path in directory.rglob("*") if path.is_file())
    return "".join(f"{digest(path)}  {path.relative_to(directory).as_posix()}\n" for path in paths)


def bound_deployment(stage, manifest, expected):
    signed = {entry["path"]: entry["sha256"] for entry in manifest["artifacts"]}.get(DEPLOYMENT)
    if signed is None and expected is None:
        return None
    description = stage / "extracted" / DEPLOYMENT
    if signed is None or signed != expected or digest(description) != signed:
        raise ValueError("The runtime archive does not contain the independently selected deployment")
    selected = read_json(description)
    if selected["candidate_commit"] != manifest["candidate_commit"]:
        raise ValueError("The deployment description does not belong to the archived candidate")
    record = read_json(stage / "deployment-observed.json")
    receipts = (*[f"{phase}-egress.json" for phase in PHASES], *OBSERVATIONS)
    if (record.get("deployment") != {**selected, "deployment_sha256": signed}
            or record.get("files") != {name: digest(stage / name) for name in receipts}):
        raise ValueError("Lifecycle observations do not attest to the signed deployment and phase receipts")
    return record["deployment"]


def runtime(stage, destination, expected_commit, public_key, trusted, classification, *, deployment_sha256=None):
    archive = stage / ARCHIVE
    manifest = verify_archive(archive, public_key, trusted)
    if manifest["candidate_commit"] != expected_commit or manifest.get("baseline_commit") != BASELINE_REVISION:
        raise ValueError("The signed archive does not contain the expected candidate and baseline")
    if manifest.get("model_variant") != DEFAULT_VARIANT:
        raise ValueError("The signed archive selects a different model variant")
    extracted = stage / "extracted"
    verify_signature(public_key, trusted, extracted / "manifest.json", extracted / "manifest.sig")
    if read_json(extracted / "manifest.json") != manifest:
        raise ValueError("The detached and archive manifests differ")
    deployment = bound_deployment(stage, manifest, deployment_sha256)
    log = (stage / "install.log").read_text(encoding="utf-8")
    install = json.loads(log[log.rfind("\n{\n") + 1:])
    if install["candidate_commit"] != expected_commit or install["verified_artifacts"] != len(manifest["artifacts"]):
        raise ValueError("The clean install does not attest to this archive's candidate")
    sbom_checksum = None
    if manifest["schema_version"] == 2:
        sbom_checksum = next(entry["sha256"] for entry in manifest["artifacts"] if entry["path"] == SBOM)
        if digest(extracted / SBOM) != sbom_checksum or install.get("sbom_sha256") != sbom_checksum:
            raise ValueError("The clean install does not attest to the archive's signed SBOM")
    phase_results = {}
    with publication(destination) as ready:
        evidence = ready / "evidence"
        evidence.mkdir()
        for phase in PHASES:
            name = f"{phase}-egress.json"
            trace = read_json(stage / name)
            phase_results[phase] = {key: trace[key] for key in (
                "child_status", "traced_processes_and_threads", "non_loopback_attempts", "unresolved_destinations",
            )}
            shutil.copyfile(stage / name, evidence / name)
        for name in (*OBSERVATIONS, "openssl-verification.txt"):
            shutil.copyfile(stage / name, evidence / name)
        if deployment is not None:
            shutil.copyfile(stage / "deployment-observed.json", evidence / "deployment-observed.json")
            shutil.copyfile(extracted / DEPLOYMENT, evidence / "deployment.json")
            if (stage / "proxy-extraction-egress.json").is_file():
                for name in ("proxy-extraction-egress.json", "proxy-extracted.json"):
                    shutil.copyfile(stage / name, evidence / name)
        write_json(evidence / "install-observed.json", install)
        shutil.copyfile(archive, ready / ARCHIVE)
        shutil.copyfile(public_key, ready / "kavach-qualification-public.pem")
        for name in ("manifest.json", "manifest.sig"):
            shutil.copyfile(extracted / name, ready / name)
        summary = {
            "classification": classification, "candidate_commit": expected_commit,
            "baseline_commit": BASELINE_REVISION, "model_variant": DEFAULT_VARIANT,
            "archive_sha256": digest(ready / ARCHIVE), "signature": manifest["signature"],
            "signed_artifacts": len(manifest["artifacts"]), "install": install, "phases": phase_results,
        }
        if deployment is not None:
            summary["deployment"] = deployment
        if sbom_checksum is not None:
            shutil.copyfile(extracted / SBOM, ready / Path(SBOM).name)
            summary["sbom"] = {"format": "CycloneDX 1.6", "path": Path(SBOM).name, "sha256": sbom_checksum}
        write_json(ready / "delivery.json", summary)
        (ready / f"{ARCHIVE}.sha256").write_text(f"{summary['archive_sha256']}  {ARCHIVE}\n", encoding="utf-8")
        (ready / "SHA256SUMS").write_text(checksums(ready), encoding="utf-8")
    return summary


def identify_capture(path, commitment, commit, profile, *, real):
    capture = read_json(path)
    if (capture["case_sha256"] != commitment["holdout_sha256"] or capture["source_commit"] != commit
            or capture["profile"] != profile or capture["case_count"] != commitment["documents"]
            or capture["case_task_count"] != commitment["paired_task_operations"]):
        raise ValueError("Capture does not match the released holdout, source revision and profile")
    rows = capture["results"]
    jobs = {(row["case_id"], row["task"]) for row in rows}
    if len(rows) != len(jobs) or len(jobs) != commitment["paired_task_operations"]:
        raise ValueError("Use a complete capture with no duplicate case and task pairs")
    provenance = capture["model_provenance"]
    if real:
        if provenance != asset_records(DEFAULT_VARIANT) or type(capture["model_requests"]) is not int:
            raise ValueError("Real-model capture does not use the expected pinned model and runtime")
    elif provenance is not None or capture["model_requests"] is not None:
        raise ValueError("Keep fixture and real-model captures separately labeled")
    return {
        "source_commit": commit, "profile": profile, "model_variant": DEFAULT_VARIANT if real else None,
        "task_count": len(jobs), "model_requests": capture["model_requests"], "sha256": digest(path),
    }


def blind(destination, commitment_path, holdout, candidate_path, candidate_commit, score_path, *,
          baseline_real=None, baseline_fixture=None, operational_evidence=None, judgments=None,
          metadata_counterfactuals=None):
    commitment = read_json(commitment_path)
    if digest(holdout) != commitment["holdout_sha256"]:
        raise ValueError("Released holdout does not match the pre-tuning commitment")
    report = read_json(score_path)
    binding = report.get("scored_inputs", {})
    if (binding.get("case_sha256") != commitment["holdout_sha256"]
            or binding.get("source_commit") != candidate_commit
            or binding.get("capture_fingerprint") != capture_fingerprint(read_json(candidate_path))):
        raise ValueError("Score does not belong to the delivered candidate capture and holdout")
    inputs = {
        "operational-evidence.json": (operational_evidence, binding.get("operational_evidence_sha256")),
        "judgments.json": (judgments, binding.get("judgments_sha256")),
        "metadata-counterfactuals.json": (metadata_counterfactuals, report.get("metadata_counterfactual_sha256")),
    }
    for name, (source, expected) in inputs.items():
        if (source is None) != (expected is None) or source is not None and digest(source) != expected:
            raise ValueError(f"Supply the exact scored input for {name}")
    score = report["scorecard"]
    captures = {
        "candidate-capture.json": (candidate_path, candidate_commit, "high-assurance", True),
    }
    if baseline_real is not None:
        captures["baseline-real-capture.json"] = (baseline_real, BASELINE_REVISION, "structural", True)
    if baseline_fixture is not None:
        captures["baseline-fixture-capture.json"] = (baseline_fixture, BASELINE_REVISION, "structural", False)
    summary = {
        "holdout_sha256": commitment["holdout_sha256"], "real_baseline_supplied": baseline_real is not None,
        "scorecard_status": score["status"], "score": score["score"],
        "all_required_targets_met": score["all_required_targets_met"], "blockers": score["blockers"],
        "score_report_sha256": digest(score_path), "captures": {},
    }
    for name, (path, commit, profile, real) in captures.items():
        summary["captures"][name] = identify_capture(path, commitment, commit, profile, real=real)
    with publication(destination) as ready:
        for source, name in ((commitment_path, "holdout-commitment.json"), (holdout, "holdout-released.json"),
                             (score_path, "score-report.json")):
            shutil.copyfile(source, ready / name)
        for name, (source, _expected) in inputs.items():
            if source is not None:
                shutil.copyfile(source, ready / name)
        for name, (path, *_metadata) in captures.items():
            shutil.copyfile(path, ready / name)
        write_json(ready / "blind-delivery.json", summary)
        (ready / "SHA256SUMS").write_text(checksums(ready), encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    runtime_cli = commands.add_parser("runtime")
    runtime_cli.add_argument("--stage", type=Path, required=True)
    runtime_cli.add_argument("--destination", type=Path, required=True)
    runtime_cli.add_argument("--candidate-commit", required=True)
    runtime_cli.add_argument("--public-key", type=Path, required=True)
    runtime_cli.add_argument("--public-key-sha256", default=FINGERPRINT)
    runtime_cli.add_argument("--deployment-sha256")
    runtime_cli.add_argument("--classification", choices=("engineering-preview", "qualification-candidate"), required=True)
    blind_cli = commands.add_parser("blind")
    blind_cli.add_argument("--destination", type=Path, required=True)
    blind_cli.add_argument("--commitment", type=Path, required=True)
    blind_cli.add_argument("--released-holdout", type=Path, required=True)
    blind_cli.add_argument("--candidate-capture", type=Path, required=True)
    blind_cli.add_argument("--candidate-commit", required=True)
    blind_cli.add_argument("--score-report", type=Path, required=True)
    for option in ("operational-evidence", "judgments", "metadata-counterfactuals"):
        blind_cli.add_argument("--" + option, type=Path)
    blind_cli.add_argument("--baseline-real-capture", type=Path)
    blind_cli.add_argument("--baseline-fixture-capture", type=Path)
    args = parser.parse_args()
    if args.action == "runtime":
        result = runtime(args.stage, args.destination, args.candidate_commit, args.public_key,
                         args.public_key_sha256, args.classification, deployment_sha256=args.deployment_sha256)
    else:
        result = blind(args.destination, args.commitment, args.released_holdout, args.candidate_capture,
                       args.candidate_commit, args.score_report, baseline_real=args.baseline_real_capture,
                       baseline_fixture=args.baseline_fixture_capture, operational_evidence=args.operational_evidence,
                       judgments=args.judgments, metadata_counterfactuals=args.metadata_counterfactuals)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
