"""Create or independently verify a deterministic signed qualification archive."""

import argparse
import gzip
import hashlib
import io
import json
import shutil
import subprocess
import tarfile
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

from evaluation.qualification.deployment import PROXY_KIT_SHA256, read_deployment, verify_packaged_deployment
from evaluation.qualification.model import DEFAULT_VARIANT, digest, verify_assets
from evaluation.qualification.sbom import MAX_SBOM_BYTES, SBOM, build_sbom, verify_sbom
from evaluation.qualification.sign import fingerprint, sign_file, verify_signature


MANIFEST = "manifest.json"
SIGNATURE = "manifest.sig"
DEPLOYMENT = "assets/deployment.json"
PROXY_PREFIX = "components/haproxy/"
BASELINE_REVISION = "20cda8f979d8c93cfa42552ccd51187bd6ba2fb4"
BASELINE_PATHS = ("kavach_prerouter", "evaluation/harness.py", "evaluation/maskflow_smoke.py",
                  "evaluation/synthetic_provider.py")


def git_archive(repo, revision, archive, paths=()):
    commit = subprocess.check_output(
        ["git", "rev-parse", "--verify", "--end-of-options", f"{revision}^{{commit}}"],
        cwd=repo, text=True,
    ).strip()
    subprocess.run(["git", "archive", "--format=tar", "--output", str(archive), commit, "--", *paths],
                   cwd=repo, check=True)
    return commit


def add_archive_member(archive, name, data, size, mode=0o644):
    member = tarfile.TarInfo(name)
    member.size = size
    member.mode = mode
    archive.addfile(member, data)


def archive_source(repo, revision, destination, paths=()):
    source_archive = destination.with_suffix(".tar")
    commit = git_archive(repo, revision, source_archive, paths)
    with tarfile.open(source_archive) as archive:
        archive.extractall(destination, filter="data")
    return commit


def deployment_inputs(source, candidate, description, deployment_sha256, proxy_kit, proxy_root):
    if description is None and all(option is None for option in (deployment_sha256, proxy_kit, proxy_root)):
        return None, []
    if description is None or deployment_sha256 is None:
        raise ValueError("Provide the deployment description and its independent SHA-256")
    deployment = read_deployment(source, description, deployment_sha256, proxy_root)
    if deployment.record["candidate_commit"] != candidate:
        raise ValueError("Deployment does not select the archived candidate commit")
    inventory = deployment.record["proxy_kit_files"]
    if bool(inventory) != (proxy_kit is not None):
        raise ValueError("Provide the complete Debian operator kit only for a proxy deployment")
    files = [(DEPLOYMENT, description)]
    if proxy_kit is not None:
        root = proxy_kit.resolve(strict=True)
        for relative in inventory:
            path = root / relative
            if not path.resolve().is_relative_to(root) or not path.is_file() or path.is_symlink():
                raise ValueError(f"Missing or unsafe Debian operator kit member {relative}")
            files.append((PROXY_PREFIX + relative, path))
    return deployment, files


def build(repo, revision, assets, wheelhouse, private_key, public_key, target, *, model_variant=DEFAULT_VARIANT,
          baseline_revision=None, deployment_file=None, deployment_sha256=None, proxy_kit=None, proxy_root=None):
    verified_assets = verify_assets(assets, model_variant)
    trusted = fingerprint(public_key)
    wheels = sorted(wheelhouse.glob("*.whl"))
    if not wheels:
        raise ValueError("No locked wheels were found in the supplied wheelhouse")
    with TemporaryDirectory(prefix="kavach-package-") as temporary:
        work = Path(temporary)
        source = work / "source"
        baseline = work / "baseline"
        candidate = archive_source(repo, revision, source, (".", ":(exclude)workbench", ":(exclude)training"))
        previous = archive_source(repo, baseline_revision, baseline, BASELINE_PATHS) if baseline_revision else None
        deployment, deployment_files = deployment_inputs(source, candidate, deployment_file, deployment_sha256,
                                                         proxy_kit, proxy_root)
        files = [
            (path.relative_to(work).as_posix(), path)
            for directory in (source, baseline) for path in directory.rglob("*") if path.is_file()
        ]
        files.extend((f"assets/{name}", assets / name) for name in verified_assets["files"])
        files.extend((f"wheelhouse/{path.name}", path) for path in wheels)
        files.extend(deployment_files)
        files.sort()
        artifacts = []
        for name, path in files:
            if path.is_symlink():
                raise ValueError(f"Bundle input {name} must be a regular file")
            with path.open("rb") as stream:
                marker = stream.read(128)
            if marker.startswith(b"-----BEGIN ") and b"PRIVATE KEY-----" in marker:
                raise ValueError(f"Bundle input {name} contains a private key")
            artifacts.append({
                "path": name, "size": path.stat().st_size, "sha256": digest(path),
                "executable": bool(path.stat().st_mode & 0o111),
            })
        if deployment is not None:
            verify_packaged_deployment({entry["path"]: entry["sha256"] for entry in artifacts}, deployment)
        manifest = {
            "schema_version": 2, "candidate_commit": candidate, "baseline_commit": previous,
            "model_variant": model_variant,
            "signature": {"algorithm": "Ed25519", "public_key_sha256": trusted},
            "artifacts": artifacts,
        }
        sbom = build_sbom(dict(files), manifest, verified_assets)
        sbom_path = work / "sbom.cdx.json"
        sbom_path.write_text(json.dumps(sbom, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
        size = sbom_path.stat().st_size
        if size > MAX_SBOM_BYTES:
            raise ValueError("The SBOM exceeds the signed verifier's size limit")
        artifacts.append({"path": SBOM, "size": size, "sha256": digest(sbom_path), "executable": False})
        files.append((SBOM, sbom_path))
        manifest_bytes = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode()
        manifest_file = work / MANIFEST
        signature_file = work / SIGNATURE
        manifest_file.write_bytes(manifest_bytes)
        sign_file(private_key, manifest_file, signature_file)
        verify_signature(public_key, trusted, manifest_file, signature_file)
        signature_bytes = signature_file.read_bytes()
        with target.open("xb") as outfile:
            with gzip.GzipFile(filename="", mode="wb", fileobj=outfile, mtime=0, compresslevel=1) as compressed:
                with tarfile.open(mode="w|", fileobj=compressed) as archive:
                    add_archive_member(archive, MANIFEST, io.BytesIO(manifest_bytes), len(manifest_bytes))
                    add_archive_member(archive, SIGNATURE, io.BytesIO(signature_bytes), len(signature_bytes))
                    for (name, path), entry in zip(files, artifacts, strict=True):
                        with path.open("rb") as stream:
                            add_archive_member(archive, name, stream, entry["size"],
                                               0o755 if entry["executable"] else 0o644)
    return manifest


def safe_artifact_name(name):
    path = PurePosixPath(name)
    if (path.is_absolute() or len(path.parts) < 2 or ".git" in path.parts or ".." in path.parts
            or path.as_posix() != name or not (path.parts[0] in {"source", "baseline", "assets", "wheelhouse"}
                                              or name.startswith(PROXY_PREFIX))):
        raise ValueError("Manifest contains an unsafe artifact name")
    return name


def checked_manifest(path, signature, public_key, trusted):
    verify_signature(public_key, trusted, path, signature)
    manifest = json.loads(path.read_bytes())
    version = manifest["schema_version"]
    if type(version) is not int or version not in {1, 2} or manifest["signature"] != {
        "algorithm": "Ed25519", "public_key_sha256": trusted,
    }:
        raise ValueError("Signature metadata differs from the configured trust root")
    files = {safe_artifact_name(entry["path"]): entry for entry in manifest["artifacts"]}
    if len(files) != len(manifest["artifacts"]):
        raise ValueError("Manifest contains duplicate paths")
    if (version == 2) != (SBOM in files) or (SBOM in files and not 0 < files[SBOM]["size"] <= MAX_SBOM_BYTES):
        raise ValueError("Manifest does not contain the expected bounded SBOM")
    verify_component_inventory(files)
    return manifest, files


def verify_component_inventory(files):
    proxy = {name.removeprefix(PROXY_PREFIX): entry["sha256"]
             for name, entry in files.items() if name.startswith(PROXY_PREFIX)}
    if proxy:
        kit_sum = proxy.pop("SHA256SUMS", None)
        sums = "".join(f"{checksum}  {name}\n" for name, checksum in sorted(proxy.items()))
        if (DEPLOYMENT not in files or kit_sum != PROXY_KIT_SHA256
                or hashlib.sha256(sums.encode()).hexdigest() != kit_sum):
            raise ValueError("Signed proxy component inventory does not match the pinned Debian operator kit")


def check_stream(stream, entry, output=None):
    checksum = hashlib.sha256()
    total = 0
    while block := stream.read(1 << 20):
        checksum.update(block)
        total += len(block)
        if output is not None:
            output.write(block)
    if total != entry["size"] or checksum.hexdigest() != entry["sha256"]:
        raise ValueError(f"Artifact hash or size mismatch for {entry['path']}")


def verify_archive(archive_path, public_key, trusted, extract=None):
    if extract is not None and extract.exists():
        raise ValueError("Extraction destination must be new")
    parent = None if extract is None else extract.parent
    with TemporaryDirectory(prefix="kavach-verify-", dir=parent) as temporary:
        work = Path(temporary)
        with tarfile.open(archive_path, mode="r|gz") as archive:
            for name, limit in ((MANIFEST, 1 << 22), (SIGNATURE, 64)):
                part = archive.next()
                if part is None or part.name != name or not part.isfile() or part.size > limit:
                    raise ValueError(f"Expected signed archive member {name}")
                (work / name).write_bytes(archive.extractfile(part).read())
            manifest, files = checked_manifest(work / MANIFEST, work / SIGNATURE, public_key, trusted)
            while (part := archive.next()) is not None:
                if part.name not in files or not part.isfile():
                    raise ValueError("Archive has an unsigned, duplicate or non-file member")
                entry = files.pop(part.name)
                mode = 0o755 if entry["executable"] else 0o644
                if part.mode != mode or part.size != entry["size"]:
                    raise ValueError(f"Archive header does not match {part.name}")
                with archive.extractfile(part) as stream:
                    if extract is None and part.name != SBOM:
                        check_stream(stream, entry)
                    else:
                        target = work / part.name
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with target.open("xb") as output:
                            check_stream(stream, entry, output)
                        target.chmod(mode)
            if files:
                raise ValueError("Archive omitted one or more signed artifacts")
            if manifest["schema_version"] == 2:
                verify_sbom((work / SBOM).read_bytes(), manifest)
        if extract is not None:
            extract.mkdir(mode=0o700)
            for child in work.iterdir():
                shutil.move(child, extract / child.name)
    return manifest


def verify_tree(root, public_key, trusted):
    manifest, files = checked_manifest(root / MANIFEST, root / SIGNATURE, public_key, trusted)
    for path in root.rglob("*"):
        name = path.relative_to(root).as_posix()
        if path.is_symlink():
            raise ValueError("Extracted bundle contains a symbolic link")
        if not path.is_file() or name in {MANIFEST, SIGNATURE}:
            continue
        if name not in files:
            raise ValueError("Extracted bundle contains an unsigned file")
        entry = files.pop(name)
        if bool(path.stat().st_mode & 0o111) != entry["executable"]:
            raise ValueError(f"Executable mode mismatch for {name}")
        with path.open("rb") as stream:
            check_stream(stream, entry)
    if files:
        raise ValueError("Extracted bundle omitted one or more signed artifacts")
    if manifest["schema_version"] == 2:
        verify_sbom((root / SBOM).read_bytes(), manifest)
    return manifest


def extract_proxy(bundle, public_key, trusted, deployment_sha256, destination):
    if destination.exists() or destination.resolve().is_relative_to(bundle.resolve()):
        raise ValueError("Use a new private proxy directory outside the verified bundle")
    manifest = verify_tree(bundle, public_key, trusted)
    artifacts = {entry["path"]: entry["sha256"] for entry in manifest["artifacts"]}
    packages = [bundle / name for name in artifacts
                if name.startswith(PROXY_PREFIX + "binary/") and name.endswith(".deb")]
    if not packages or artifacts.get(DEPLOYMENT) != deployment_sha256:
        raise ValueError("The signed archive does not contain the independently selected proxy deployment")
    with TemporaryDirectory(prefix="kavach-proxy-", dir=destination.parent) as temporary:
        root = Path(temporary) / "root"
        root.mkdir(mode=0o700)
        for package in sorted(packages):
            subprocess.run(["dpkg-deb", "-x", str(package), str(root)], check=True)
        root.chmod(0o700)
        deployment = read_deployment(bundle / "source", bundle / DEPLOYMENT, deployment_sha256, root)
        if deployment.record["candidate_commit"] != manifest["candidate_commit"]:
            raise ValueError("Deployment does not select the archived candidate commit")
        verify_packaged_deployment(artifacts, deployment)
        if destination.exists():
            raise ValueError("The proxy extraction path became occupied")
        root.rename(destination)
    return deployment.evidence()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    create = commands.add_parser("build")
    create.add_argument("--repo", type=Path, default=Path.cwd())
    create.add_argument("--revision", default="HEAD")
    create.add_argument("--baseline-revision", default=BASELINE_REVISION)
    create.add_argument("--asset-dir", type=Path, required=True)
    create.add_argument("--model-variant", default=DEFAULT_VARIANT)
    create.add_argument("--wheelhouse", type=Path, required=True)
    create.add_argument("--private-key", type=Path, required=True)
    create.add_argument("--public-key", type=Path, required=True)
    create.add_argument("--archive", type=Path, required=True)
    create.add_argument("--deployment-file", type=Path)
    create.add_argument("--deployment-sha256")
    create.add_argument("--proxy-kit", type=Path)
    create.add_argument("--proxy-root", type=Path)
    verify = commands.add_parser("verify")
    verify.add_argument("--archive", type=Path, required=True)
    verify.add_argument("--public-key", type=Path, required=True)
    verify.add_argument("--public-key-sha256", required=True)
    verify.add_argument("--extract", type=Path)
    proxy = commands.add_parser("extract-proxy")
    proxy.add_argument("--bundle", type=Path, required=True)
    proxy.add_argument("--public-key", type=Path, required=True)
    proxy.add_argument("--public-key-sha256", required=True)
    proxy.add_argument("--deployment-sha256", required=True)
    proxy.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "extract-proxy":
        observed = extract_proxy(args.bundle, args.public_key, args.public_key_sha256,
                                 args.deployment_sha256, args.output)
        print(json.dumps(observed, indent=2, sort_keys=True))
        return
    if args.action == "build":
        result = build(args.repo, args.revision, args.asset_dir, args.wheelhouse,
                       args.private_key, args.public_key, args.archive, model_variant=args.model_variant,
                       baseline_revision=args.baseline_revision, deployment_file=args.deployment_file,
                       deployment_sha256=args.deployment_sha256, proxy_kit=args.proxy_kit, proxy_root=args.proxy_root)
    else:
        result = verify_archive(args.archive, args.public_key, args.public_key_sha256, args.extract)
    print(json.dumps({"candidate_commit": result["candidate_commit"], "baseline_commit": result.get("baseline_commit"),
                      "model_variant": result.get("model_variant", DEFAULT_VARIANT),
                      "artifacts": len(result["artifacts"]),
                      "signature": result["signature"]}, indent=2))


if __name__ == "__main__":
    main()
