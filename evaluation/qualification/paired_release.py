"""Sign and replay the gateway and workbench as one offline transfer."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

from evaluation.qualification.egress import network_scope
from evaluation.qualification.model import digest
from evaluation.qualification.offline import install
from evaluation.qualification.pack import git_archive, verify_archive
from evaluation.qualification.sign import fingerprint, sign_file, verify_signature


ARTIFACTS = ("gateway.tar.gz", "workbench-source.tar", "npm-cache.tar")
COMMIT = re.compile(r"[0-9a-f]{40}")


def assemble(bundle, workbench, revision, cache, private_key, public_key, destination):
    trusted = fingerprint(public_key)
    gateway = verify_archive(bundle, public_key, trusted)
    cache = cache / "_cacache"
    if cache.is_symlink() or not cache.is_dir() or not (cache / "content-v2").is_dir():
        raise ValueError("Use a dedicated npm cache staged from the workbench lockfile")

    with TemporaryDirectory(dir=destination.parent, prefix=".paired-") as temporary:
        stage = Path(temporary) / "release"
        stage.mkdir(mode=0o700)
        shutil.copyfile(bundle, stage / ARTIFACTS[0])
        commit = git_archive(workbench, revision, stage / ARTIFACTS[1])
        with tarfile.open(stage / ARTIFACTS[2], "w") as archive:
            for path in sorted(cache.rglob("*")):
                if path.is_symlink() or not (path.is_dir() or path.is_file()):
                    raise ValueError("Unexpected npm cache entry")
                archive.add(path, arcname=path.relative_to(cache.parent), recursive=False)
        manifest = {
            "schema_version": 1,
            "gateway_commit": gateway["candidate_commit"], "workbench_commit": commit,
            "artifacts": {name: digest(stage / name) for name in ARTIFACTS},
        }
        file = stage / "paired.json"
        file.write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        sign_file(private_key, file, stage / "paired.sig")
        verify(stage, public_key, trusted)
        if destination.exists() or destination.is_symlink():
            raise FileExistsError("Choose a new paired release directory")
        stage.rename(destination)
    return manifest


def verify(release, public_key, trusted):
    manifest_path = release / "paired.json"
    verify_signature(public_key, trusted, manifest_path, release / "paired.sig")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if (set(manifest) != {"schema_version", "gateway_commit", "workbench_commit", "artifacts"}
            or manifest["schema_version"] != 1 or set(manifest["artifacts"]) != set(ARTIFACTS)
            or any(not COMMIT.fullmatch(manifest[key]) for key in ("gateway_commit", "workbench_commit"))):
        raise ValueError("Invalid paired release manifest")
    for name, expected in manifest["artifacts"].items():
        path = release / name
        if path.is_symlink() or not path.is_file() or digest(path) != expected:
            raise ValueError(f"Invalid paired artifact: {name}")
    return manifest


def replay(release, public_key, trusted, output, node, npm):
    # Refuse connected execution before any package or application process starts.
    network_scope()
    manifest = verify(release, public_key, trusted)
    output.mkdir(mode=0o700)
    bundle, workbench, cache = (output / name for name in ("gateway", "workbench", "npm-cache"))
    gateway = verify_archive(release / ARTIFACTS[0], public_key, trusted, extract=bundle)
    if gateway["candidate_commit"] != manifest["gateway_commit"]:
        raise ValueError("The signed gateway revision differs from the pair manifest")
    venv = output / "venv"
    install_evidence = install(bundle, venv, public_key, trusted)
    for artifact, destination in ((ARTIFACTS[1], workbench), (ARTIFACTS[2], cache)):
        destination.mkdir()
        with tarfile.open(release / artifact) as archive:
            archive.extractall(destination, filter="data")
    env = {**os.environ, "NEXT_TELEMETRY_DISABLED": "1", "CI": "true",
           "PATH": str(node.parent) + os.pathsep + os.environ["PATH"]}
    with (output / "workbench-build.log").open("wb") as log:
        for arguments in (["ci", "--offline", "--no-audit", "--no-fund", "--cache", str(cache)],
                          ["run", "typecheck"], ["run", "build"]):
            subprocess.run([str(node), str(npm), *arguments], cwd=workbench, env=env,
                           check=True, stdout=log, stderr=subprocess.STDOUT)
    fixture_env = dict(os.environ)
    deployment = bundle / "assets" / "deployment.json"
    if deployment.is_file():
        fixture_env["KAVACH_EVALUATION_DEPLOYMENT"] = str(deployment)
        fixture_env["KAVACH_EVALUATION_DEPLOYMENT_SHA256"] = digest(deployment)
    observed = subprocess.check_output([
        str(venv / "bin/python"), "-m", "evaluation.qualification.paired_workbench",
        "--workbench", str(workbench), "--node", str(node),
    ], cwd=bundle / "source", env=fixture_env)
    report = {"pair": manifest, "gateway_install": install_evidence,
              "workbench_build": "passed", "workbench_fixture": json.loads(observed)}
    if deployment.is_file():
        report["deployment_sha256"] = fixture_env["KAVACH_EVALUATION_DEPLOYMENT_SHA256"]
    (output / "paired-replay.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("assemble")
    for field in ("gateway", "workbench", "npm-cache", "private-key", "public-key", "destination"):
        create.add_argument("--" + field, type=Path, required=True)
    create.add_argument("--workbench-revision", required=True)
    for name in ("verify", "replay"):
        command = commands.add_parser(name)
        for field in ("release", "public-key"):
            command.add_argument("--" + field, type=Path, required=True)
        command.add_argument("--public-key-sha256", required=True)
        if name == "replay":
            for field in ("output", "node", "npm"):
                command.add_argument("--" + field, type=Path, required=True)
    args = parser.parse_args()
    if args.command == "assemble":
        result = assemble(args.gateway, args.workbench, args.workbench_revision, args.npm_cache,
                          args.private_key, args.public_key, args.destination)
    elif args.command == "verify":
        result = verify(args.release, args.public_key, args.public_key_sha256)
    else:
        result = replay(args.release.resolve(), args.public_key.resolve(), args.public_key_sha256,
                        args.output.resolve(), args.node.absolute(), args.npm.resolve(strict=True))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
