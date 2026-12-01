import json
import shutil
import subprocess
from argparse import Namespace
from stat import S_IMODE

import pytest

from evaluation.qualification import deployment, pack, pack_delivery
from evaluation.qualification.sbom import SBOM
from evaluation.qualification.sign import generate_keypair


@pytest.fixture
def transfer(tmp_path, offline_bundle_assets):
    assets, wheels = offline_bundle_assets
    repo = tmp_path / "source"
    repo.mkdir()
    (repo / "requirements.lock").write_text("fixture==1.0\n")
    for file in deployment.ENTRYPOINTS.values():
        path = repo / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# synthetic launcher\n")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid",
                    "commit", "-qm", "fixture"], cwd=repo, check=True)
    private, public = tmp_path / "private.pem", tmp_path / "public.pem"
    trust = generate_keypair(private, public)
    return repo, assets, wheels, private, public, trust


def test_signed_native_description_and_lifecycle_receipts(tmp_path, transfer):
    repo, assets, wheels, private, public, trust = transfer
    description = tmp_path / "deployment.json"
    selected = deployment.describe(Namespace(source=repo, output=description, launcher="native", gateway_workers=4,
                                             blocking_workers=1, proxy_file=[], proxy_kit_manifest=None, proxy_root=None))
    archive = tmp_path / "bundle.tar.gz"
    with pytest.raises(ValueError, match="independent SHA-256"):
        pack.build(repo, "HEAD", assets, wheels, private, public, archive, deployment_file=description)
    manifest = pack.build(repo, "HEAD", assets, wheels, private, public, archive,
                          deployment_file=description, deployment_sha256=selected)
    stage = tmp_path / "stage"
    stage.mkdir()
    pack.verify_archive(archive, public, trust, stage / "extracted")
    for name in (*[f"{phase}-egress.json" for phase in pack_delivery.PHASES], *pack_delivery.OBSERVATIONS):
        (stage / name).write_text("synthetic receipt\n")
    actual = {**json.loads(description.read_bytes()), "deployment_sha256": selected}
    pack_delivery.write_json(stage / "deployment-observed.json", {
        "deployment": actual, "files": {path.name: pack.digest(path) for path in stage.glob("*.*")},
    })
    assert pack_delivery.bound_deployment(stage, manifest, selected) == actual
    with pytest.raises(ValueError, match="independently selected deployment"):
        pack_delivery.bound_deployment(stage, manifest, None)
    (stage / "fixture-observed.json").write_text("wrong receipt\n")
    with pytest.raises(ValueError, match="phase receipts"):
        pack_delivery.bound_deployment(stage, manifest, selected)


def test_proxy_bundle_enforces_exact_kit_and_extracts_verified_bytes(tmp_path, transfer, monkeypatch):
    if shutil.which("dpkg-deb") is None:
        pytest.skip("The proxy operator needs dpkg-deb")
    repo, assets, wheels, private, public, trust = transfer
    package, kit = tmp_path / "pkg", tmp_path / "kit"
    (kit / "binary").mkdir(parents=True)
    (package / "DEBIAN").mkdir(parents=True)
    (package / "DEBIAN").chmod(0o755)
    (package / "DEBIAN/control").write_text("Package: test-qualification-proxy\nVersion: 1\nArchitecture: all\n"
                                             "Maintainer: Fixture <test@example.invalid>\nDescription: Test fixture\n")
    program_name = "usr/sbin/test-qualification-proxy"
    program = package / program_name
    program.parent.mkdir(parents=True)
    program.write_bytes(b"synthetic runtime bytes")
    program.chmod(0o755)
    binary = "binary/test-qualification-proxy.deb"
    subprocess.run(["dpkg-deb", "--build", str(package), str(kit / binary)], check=True, capture_output=True)
    (kit / "notices").mkdir()
    notice = "notices/test-qualification-proxy.copyright"
    (kit / notice).write_text("test notice\n")
    inventory = kit / "SHA256SUMS"
    inventory.write_text("".join(f"{pack.digest(kit / path)}  {path}\n" for path in sorted((binary, notice))))
    for module in (deployment, pack):
        monkeypatch.setattr(module, "PROXY_KIT_SHA256", pack.digest(inventory))
    monkeypatch.setattr(deployment, "PROXY_RUNTIME_FILES", {program_name: pack.digest(program)})
    description = tmp_path / "deployment.json"
    selected = deployment.describe(Namespace(source=repo, output=description, launcher="leastconn", gateway_workers=4,
                                             blocking_workers=1, proxy_file=[program_name], proxy_kit_manifest=inventory,
                                             proxy_root=package))
    archive, extracted, private_runtime = (tmp_path / name for name in ("bundle.tar.gz", "extracted", "runtime"))
    options = {"deployment_file": description, "deployment_sha256": selected, "proxy_kit": kit, "proxy_root": package}
    original = (kit / notice).read_bytes()
    (kit / notice).write_bytes(b"unexpected notice")
    with pytest.raises(ValueError, match="complete redistributable kit"):
        pack.build(repo, "HEAD", assets, wheels, private, public, archive, **options)
    assert not archive.exists()
    (kit / notice).write_bytes(original)
    manifest = pack.build(repo, "HEAD", assets, wheels, private, public, archive, **options)
    assert pack.verify_archive(archive, public, trust, extracted) == manifest
    components = {item["name"]: item for item in json.loads((extracted / SBOM).read_bytes())["components"]}
    assert components["test-qualification-proxy"]["version"] == "1"
    assert {entry["value"] for entry in components["test-qualification-proxy"]["properties"]} == {
        "all", "components/haproxy/" + notice,
    }
    with pytest.raises(ValueError, match="independently selected proxy deployment"):
        pack.extract_proxy(extracted, public, trust, "0" * 64, private_runtime)
    assert not private_runtime.exists()
    observation = pack.extract_proxy(extracted, public, trust, selected, private_runtime)
    assert observation["deployment_sha256"] == selected
    assert (private_runtime / program_name).read_bytes() == program.read_bytes()
    assert (private_runtime / program_name).stat().st_mode & 0o111
    assert S_IMODE(private_runtime.stat().st_mode) == 0o700
    assert not list(extracted.rglob("*.pem"))
