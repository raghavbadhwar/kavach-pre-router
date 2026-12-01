import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from evaluation.qualification import pack, pack_delivery
from evaluation.qualification.egress import summarize_trace
from evaluation.qualification.model import MODEL_NAME, record_model
from evaluation.qualification.sbom import SBOM, verify_sbom
from evaluation.qualification.sign import generate_keypair
from evaluation.synthetic_provider import fixture_provider


def test_recorded_model_relays_exact_provider_bytes():
    body = b'{"model":"kavach-qualification-local", "messages":[{"role":"user","content":"fictional"}]}'
    with fixture_provider() as fixture, record_model(fixture.url) as provider:
        with httpx.Client(trust_env=False) as client:
            response = client.post(provider.url + "/v1/chat/completions", content=body)
    assert response.status_code == 200
    assert fixture.requests[0]["body"] == provider.requests[0]["body"] == body
    assert provider.requests[0]["response"] == response.content
    assert json.loads(response.content)["model"] == MODEL_NAME


def test_trace_retains_blocked_nonloopback_attempts(tmp_path):
    trace = tmp_path / "trace.1"
    trace.write_text(
        'execve("/private/location/llama-server", [""...], 0x0) = 0\n'
        'connect(3, {sa_family=AF_INET, sin_port=htons(80), sin_addr=inet_addr("192.0.2.1")}, 16) = -1 ENETUNREACH\n'
        'connect(4, {sa_family=AF_INET6, sin6_port=htons(50), inet_pton(AF_INET6, "::1", &sin6_addr)}, 28) = 0\n'
    )
    result = summarize_trace([trace])
    assert result["non_loopback_attempts"] == 1
    assert result["unresolved_destinations"] == 0
    assert result["executables"] == {"llama-server": 1}
    assert "/private/location" not in json.dumps(result)


def test_trace_counts_unclassified_ipc_even_when_connection_fails(tmp_path):
    trace = tmp_path / "trace.1"
    trace.write_text(
        'connect(4, {sa_family=AF_UNIX, sun_path="/private/proxy"}, 16) = -1 ENOENT (No such file)\n'
        'sendto(5, ""..., 3, 0, {sa_family=AF_UNIX, sun_path=@"relay"}, 10) = 3\n'
        'connect(6, {sa_family=AF_VSOCK, svm_port=10, svm_cid=2}, 16) = -1 ENODEV\n'
        'connect(7, {sa_family=AF_UNIX, sun_path="/run/nscd/socket"}, 16) = -1 ENOENT (No such file)\n'
    )
    result = summarize_trace([trace])
    assert result["unresolved_destinations"] == 3
    assert result["unix_destination_attempts"] == 3
    assert result["absent_local_name_cache_probes"] == 1
    assert "/private/proxy" not in json.dumps(result)


def test_bundle_reproducibility_fingerprint_and_tamper_detection(tmp_path, monkeypatch, offline_bundle_assets):
    repo = tmp_path / "repo"
    assets, wheels = offline_bundle_assets
    repo.mkdir()
    (repo / "README.md").write_text("fictional source\n")
    (repo / "requirements.lock").write_text("fixture==1.0\n")
    for name in ("kavach_prerouter/__init__.py", *pack.BASELINE_PATHS[1:]):
        item = repo / name
        item.parent.mkdir(parents=True, exist_ok=True)
        item.write_text("# synthetic baseline module\n")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "add", "--", "README.md", "requirements.lock", *pack.BASELINE_PATHS], cwd=repo, check=True)
    subprocess.run([
        "git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "fixture",
    ], cwd=repo, check=True)

    private_key, public_key = tmp_path / "private.pem", tmp_path / "public.pem"
    trusted = generate_keypair(private_key, public_key)
    archive_a, archive_b = tmp_path / "a.tar.gz", tmp_path / "b.tar.gz"
    pack.build(repo, "HEAD", assets, wheels, private_key, public_key, archive_a, baseline_revision="HEAD")
    pack.build(repo, "HEAD", assets, wheels, private_key, public_key, archive_b, baseline_revision="HEAD")
    assert archive_a.read_bytes() == archive_b.read_bytes()
    with pytest.raises(ValueError, match="trusted fingerprint"):
        pack.verify_archive(archive_a, public_key, "0" * 64)

    lifecycle = Path(__file__).resolve().parents[1] / "evaluation/qualification/offline-lifecycle.sh"
    untrusted_stage = tmp_path / "untrusted-stage"
    attempt = subprocess.run([
        "bash", str(lifecycle), str(archive_a), str(public_key), "0" * 64, str(untrusted_stage),
    ], env={**os.environ, "KAVACH_LAB_PYTHON": sys.executable}, text=True, capture_output=True)
    assert attempt.returncode != 0 and "separately trusted fingerprint" in attempt.stderr
    assert not (untrusted_stage / "extracted").exists()
    assert not (untrusted_stage / "install.log").exists()

    extracted = tmp_path / "extracted"
    manifest = pack.verify_archive(archive_a, public_key, trusted, extracted)
    assert manifest["schema_version"] == 2 and len(manifest["artifacts"]) == 16
    assert manifest["baseline_commit"] == manifest["candidate_commit"]
    assert (extracted / "baseline/evaluation/harness.py").is_file()
    assert pack.verify_tree(extracted, public_key, trusted) == manifest
    assert not list(extracted.rglob("*.pem"))
    sbom_file = extracted / SBOM
    original = sbom_file.read_bytes()
    sbom = json.loads(original)
    components = {entry["name"]: entry for entry in sbom["components"]}
    assert components["fixture"]["version"] == "1.0"
    assert components["fixture"]["licenses"] == [{"expression": "MIT"}]
    assert components["Fixture model"]["type"] == "machine-learning-model"
    assert components["Fixture runtime"]["properties"][0]["value"] == "assets/runtime-LICENSE"
    sbom["components"].pop()
    with pytest.raises(ValueError, match="SBOM does not match"):
        verify_sbom(json.dumps(sbom), manifest)
    sbom_file.write_bytes(original + b" ")
    with pytest.raises(ValueError, match="Artifact hash or size mismatch"):
        pack.verify_tree(extracted, public_key, trusted)
    sbom_file.write_bytes(original)

    stage = tmp_path / "lifecycle"
    stage.mkdir()
    shutil.copyfile(archive_a, stage / pack_delivery.ARCHIVE)
    shutil.copytree(extracted, stage / "extracted")
    install = {"candidate_commit": manifest["candidate_commit"], "verified_artifacts": 16,
               "wheel_count": 1, "pip_check": "passed", "sbom_sha256": pack.digest(sbom_file)}
    (stage / "install.log").write_text("Synthetic CLI output\n" + json.dumps(install, indent=2) + "\n")
    for phase in pack_delivery.PHASES:
        pack_delivery.write_json(stage / f"{phase}-egress.json", {
            "child_status": 0, "traced_processes_and_threads": 1,
            "non_loopback_attempts": 0, "unresolved_destinations": 0,
        })
    for name in ("fixture-observed.json", "review-observed.json", "recovery-test.txt", "upgrade-observed.json",
                 "openssl-verification.txt"):
        (stage / name).write_text("synthetic\n")
    monkeypatch.setattr(pack_delivery, "BASELINE_REVISION", manifest["baseline_commit"])
    runtime_dir = tmp_path / "runtime"
    result = pack_delivery.runtime(stage, runtime_dir, manifest["candidate_commit"], public_key, trusted,
                                   "engineering-preview")
    assert result["install"] == install
    assert result["archive_sha256"] == pack.digest(archive_a)
    assert result["sbom"]["sha256"] == install["sbom_sha256"]
    assert (runtime_dir / "sbom.cdx.json").read_bytes() == original
    subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=runtime_dir, check=True)

    (extracted / "source/README.md").write_text("unexpected content\n")
    with pytest.raises(ValueError, match="Artifact hash or size mismatch"):
        pack.verify_tree(extracted, public_key, trusted)


def test_released_captures_publish_only_with_matching_scope_and_provenance(tmp_path):
    holdout = tmp_path / "unsealed.json"
    holdout.write_text("[fictional unit-test holdout bytes]\n")
    commitment = tmp_path / "commitment.json"
    candidate = tmp_path / "candidate.json"
    fixture = tmp_path / "fixture.json"
    score = tmp_path / "score.json"
    public = tmp_path / "blind"
    candidate_sha = "a" * 40
    holdout_sha = pack.digest(holdout)
    pack_delivery.write_json(commitment, {
        "holdout_sha256": holdout_sha, "documents": 1, "paired_task_operations": 2,
    })
    rows = [{"case_id": "synthetic", "task": "one"}, {"case_id": "synthetic", "task": "two"}]
    base = {"case_sha256": holdout_sha, "case_count": 1, "case_task_count": 2, "results": rows}
    pack_delivery.write_json(candidate, {
        **base, "source_commit": candidate_sha, "profile": "high-assurance", "model_requests": 1,
        "model_provenance": pack_delivery.asset_records(),
    })
    pack_delivery.write_json(fixture, {
        **base, "source_commit": pack.BASELINE_REVISION, "profile": "structural", "model_requests": None,
        "model_provenance": None,
    })
    scored_inputs = {"source_commit": candidate_sha, "case_sha256": holdout_sha,
                     "capture_fingerprint": pack_delivery.capture_fingerprint(pack_delivery.read_json(candidate))}
    report = {"scorecard": {"status": "failed", "score": 50.0, "all_required_targets_met": False,
                            "blockers": {}}, "scored_inputs": scored_inputs}
    pack_delivery.write_json(score, {**report, "scored_inputs": {**scored_inputs, "capture_fingerprint": "0" * 64}})
    with pytest.raises(ValueError, match="delivered candidate capture"):
        pack_delivery.blind(public, commitment, holdout, candidate, candidate_sha, score)
    assert not public.exists()
    pack_delivery.write_json(score, report)
    with pytest.raises(ValueError, match="expected pinned model"):
        pack_delivery.blind(public, commitment, holdout, candidate, candidate_sha, score, baseline_real=fixture)
    assert not public.exists()
    operations = tmp_path / "operations.json"
    pack_delivery.write_json(operations, {"evidence": {}})
    scored_inputs["operational_evidence_sha256"] = pack.digest(operations)
    pack_delivery.write_json(score, report)
    with pytest.raises(ValueError, match="exact scored input"):
        pack_delivery.blind(public, commitment, holdout, candidate, candidate_sha, score)
    delivery = pack_delivery.blind(public, commitment, holdout, candidate, candidate_sha, score,
                                  baseline_fixture=fixture, operational_evidence=operations)
    assert (public / "operational-evidence.json").read_bytes() == operations.read_bytes()
    assert delivery["scorecard_status"] == "failed" and not delivery["real_baseline_supplied"]
    assert not (public / "baseline-real-capture.json").exists()
    assert (public / "baseline-fixture-capture.json").read_bytes() == fixture.read_bytes()
    subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=public, check=True)
