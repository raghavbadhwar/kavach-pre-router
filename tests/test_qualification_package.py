import json
import subprocess

import httpx
import pytest

from evaluation.qualification import pack
from evaluation.qualification.egress import summarize_trace
from evaluation.qualification.model import MODEL_NAME, record_model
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


def test_bundle_reproducibility_fingerprint_and_tamper_detection(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    assets = tmp_path / "assets"
    wheels = tmp_path / "wheels"
    for directory in (repo, assets, wheels):
        directory.mkdir()
    (repo / "README.md").write_text("fictional source\n")
    for name in ("kavach_prerouter/__init__.py", *pack.BASELINE_PATHS[1:]):
        item = repo / name
        item.parent.mkdir(parents=True, exist_ok=True)
        item.write_text("# synthetic baseline module\n")
    (assets / "model.gguf").write_bytes(b"fictional test fixture")
    (wheels / "fixture.whl").write_bytes(b"fictional wheel")
    records = {"files": {"model.gguf": {"sha256": pack.digest(assets / "model.gguf")}}}
    monkeypatch.setattr(pack, "verify_assets", lambda *_: records)
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "add", "--", "README.md", *pack.BASELINE_PATHS], cwd=repo, check=True)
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

    extracted = tmp_path / "extracted"
    manifest = pack.verify_archive(archive_a, public_key, trusted, extracted)
    assert len(manifest["artifacts"]) == 11
    assert manifest["baseline_commit"] == manifest["candidate_commit"]
    assert (extracted / "baseline/evaluation/harness.py").is_file()
    assert pack.verify_tree(extracted, public_key, trusted) == manifest
    assert not list(extracted.rglob("*.pem"))
    (extracted / "source/README.md").write_text("unexpected content\n")
    with pytest.raises(ValueError, match="Artifact hash or size mismatch"):
        pack.verify_tree(extracted, public_key, trusted)
