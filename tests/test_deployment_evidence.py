import json
from pathlib import Path

import pytest

from evaluation.qualification import deployment as deploy


def described_source(tmp_path, launcher="native"):
    source = tmp_path / "source"
    entrypoint = source / deploy.ENTRYPOINTS[launcher]
    entrypoint.parent.mkdir(parents=True)
    entrypoint.write_text("# pinned public fixture")
    core = source / "kavach_prerouter"
    core.mkdir(exist_ok=True)
    (core / "app.py").write_text("# pinned gateway fixture")
    artifact = tmp_path / "deployment.json"
    record = {
        "schema_version": 1, "candidate_commit": "1" * 40, "gateway_source_sha256": deploy.source_hash(source),
        "launcher": launcher, "launcher_sha256": deploy.sha256(entrypoint), "processes_per_instance": 4,
        "blocking_workers_per_process": 1, "max_in_flight": 16, "proxy_files": {}, "proxy_kit_files": {},
    }
    return source, artifact, record


def save(path, body):
    path.write_text(json.dumps(body))
    return deploy.sha256(path)


def test_verified_description_selects_native_front_and_rejects_alternate_source(tmp_path):
    source, artifact, fields = described_source(tmp_path)
    digest = save(artifact, fields)
    choice = deploy.read_deployment(source, artifact, digest)
    argv, env = deploy.gateway_launch(source, 35890, {"KAVACH_PROFILE": "high-assurance"}, choice)
    assert argv[-6:] == ["-m", "kavach_prerouter", "--port", "35890", "--workers", "4"]
    assert env["KAVACH_BLOCKING_WORKERS"] == "1" and env["KAVACH_MAX_IN_FLIGHT"] == "16"
    with pytest.raises(ValueError, match="conflicts"):
        deploy.gateway_launch(source, 35890, {"KAVACH_MAX_IN_FLIGHT": "17"}, choice)
    with pytest.raises(ValueError, match="another source"):
        deploy.gateway_launch(tmp_path, 35890, {}, choice)
    alternate, _, _ = described_source(tmp_path / "other")
    (alternate / "kavach_prerouter/app.py").write_text("# different gateway fixture")
    with pytest.raises(ValueError, match="different gateway source"):
        deploy.from_environment(alternate, {deploy.DEPLOYMENT_ENV: str(artifact), deploy.DEPLOYMENT_DIGEST_ENV: digest})


def test_proxy_files_launcher_and_corresponding_source_are_verified_before_use(tmp_path, monkeypatch):
    source, artifact, fields = described_source(tmp_path, launcher="leastconn")
    proxy_root = tmp_path / "proxy"
    proxy_root.mkdir()
    runtime = proxy_root / "signed-runtime"
    runtime.write_text("fixture runtime bytes")
    fields["proxy_files"] = {runtime.name: deploy.sha256(runtime)}
    monkeypatch.setattr(deploy, "PROXY_RUNTIME_FILES", fields["proxy_files"])
    license_path = "notices/mock.copyright"
    license_hash = "2" * 64
    manifest = tmp_path / "SHA256SUMS"
    manifest.write_text(f"{license_hash}  {license_path}\n")
    monkeypatch.setattr(deploy, "PROXY_KIT_SHA256", deploy.sha256(manifest))
    fields["proxy_kit_files"] = deploy.proxy_kit_records(manifest)
    digest = save(artifact, fields)
    choice = deploy.read_deployment(source, artifact, digest, proxy_root)
    argv, _ = deploy.gateway_launch(source, 35890, {}, choice)
    assert argv[-6:] == ["-m", "evaluation.qualification.leastconn", "--port", "35890",
                        "--proxy-root", str(proxy_root)]
    archived = {"assets/deployment.json": digest, "source/" + deploy.ENTRYPOINTS["leastconn"]: fields["launcher_sha256"],
                "components/haproxy/SHA256SUMS": deploy.sha256(manifest)}
    with pytest.raises(ValueError, match="complete redistributable kit"):
        deploy.verify_packaged_deployment(archived, choice)
    archived["components/haproxy/" + license_path] = license_hash
    deploy.verify_packaged_deployment(archived, choice)
    runtime.write_text("different runtime bytes")
    with pytest.raises(ValueError, match="Proxy asset fingerprint"):
        deploy.read_deployment(source, artifact, digest, proxy_root)
    (source / deploy.ENTRYPOINTS["leastconn"]).write_text("# different entrypoint")
    with pytest.raises(ValueError, match="launcher fingerprint"):
        deploy.read_deployment(source, artifact, digest, proxy_root)


def test_provider_capture_requires_a_distinct_worker_group_per_lane_and_shard():
    record = {
        "deployment": {"processes_per_instance": 2}, "gateway_instances": 2, "gateway_processes_per_instance": 2,
        "shard": {"indices": [0, 1], "count": 2},
        "observed_gateway_instances": [
            {"shard": 0, "lane": 0, "worker_pids": [10, 11]},
            {"shard": 0, "lane": 1, "worker_pids": [12, 13]},
            {"shard": 1, "lane": 0, "worker_pids": [20, 21]},
            {"shard": 1, "lane": 1, "worker_pids": [22, 23]},
        ],
    }
    deploy.verify_instance_observations(record)
    record["observed_gateway_instances"][1]["worker_pids"] = [11, 12]
    with pytest.raises(ValueError, match="worker observations"):
        deploy.verify_instance_observations(record)


def test_environment_requires_an_independent_deployment_digest(tmp_path):
    with pytest.raises(ValueError, match="independent SHA-256"):
        deploy.from_environment(Path.cwd(), {deploy.DEPLOYMENT_ENV: str(tmp_path / "staged.json")})
