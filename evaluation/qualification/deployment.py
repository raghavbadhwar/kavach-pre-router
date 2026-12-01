"""Bind evaluation launches to a selected, fingerprinted gateway deployment."""

import argparse
from dataclasses import dataclass
from hashlib import sha256 as digest_bytes
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys
import time

from evaluation.capture_environment import release_commit, sha256, source_hash


DEPLOYMENT_ENV = "KAVACH_EVALUATION_DEPLOYMENT"
DEPLOYMENT_DIGEST_ENV = "KAVACH_EVALUATION_DEPLOYMENT_SHA256"
PROXY_ENV = "KAVACH_EVALUATION_PROXY_ROOT"
MODULES = {"native": "kavach_prerouter", "leastconn": "evaluation.qualification.leastconn"}
ENTRYPOINTS = {
    "native": "kavach_prerouter/__main__.py",
    "leastconn": "evaluation/qualification/leastconn.py",
}
PROXY_KIT_SHA256 = "a0b5629089e6da7e2fe07bc8bcada935e1fa33085ab31da2382979da5d769ee9"
PROXY_RUNTIME_FILES = {
    "usr/sbin/haproxy": "a57e9806ab51c75197059e5d5fc5ba6f484a952b71dfdca12cf8a4d900d35b8d",
    "usr/lib/x86_64-linux-gnu/libopentracing-c-wrapper.so.0.1.1":
        "24f0334b0340b2261f3ccf00635553002da666dc75c8466b62a3abd3cbbd5284",
    "usr/lib/x86_64-linux-gnu/libopentracing.so.1.6.0":
        "79dc32b3c22bdefb9763e0cfd5c105ee4593bd0f68c0229480a36b04bc821e78",
}
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
COMMIT = re.compile(r"[0-9a-f]{40}\Z")
SERVER_PROCESS = re.compile(r"Started server process \[(\d+)\]")
FIELDS = {
    "schema_version", "candidate_commit", "gateway_source_sha256", "launcher",
    "launcher_sha256", "processes_per_instance", "blocking_workers_per_process",
    "max_in_flight", "proxy_files", "proxy_kit_files",
}


def unique_pairs(pairs):
    converted = dict(pairs)
    if len(converted) != len(pairs):
        raise ValueError("Deployment description repeats a key.")
    return converted


def artifact_name(name):
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or not path.parts or path.as_posix() != name:
        raise ValueError("Deployment asset paths must be canonical and bundle-relative.")
    return path


def hash_matches(path, checksum):
    return (isinstance(checksum, str) and SHA256.fullmatch(checksum)
            and path.is_file() and not path.is_symlink() and sha256(path) == checksum)


def proxy_kit_records(manifest):
    if not hash_matches(manifest, PROXY_KIT_SHA256):
        raise ValueError("The supplied Debian operator-kit manifest has a different fingerprint.")
    records = {}
    for line in manifest.read_text().splitlines():
        checksum, relative = line.split("  ", 1)
        if not SHA256.fullmatch(checksum) or str(artifact_name(relative)) in records:
            raise ValueError("Invalid Debian operator-kit inventory.")
        records[relative] = checksum
    records["SHA256SUMS"] = PROXY_KIT_SHA256
    return records


@dataclass(frozen=True)
class Deployment:
    description: Path
    fingerprint: str
    source: Path
    proxy_root: Path | None
    record: dict

    @property
    def workers(self):
        return self.record["processes_per_instance"]

    @property
    def blocking_workers(self):
        return self.record["blocking_workers_per_process"]

    def evidence(self):
        return {**self.record, "deployment_sha256": self.fingerprint}

    def verifier_environment(self):
        env = {DEPLOYMENT_ENV: str(self.description), DEPLOYMENT_DIGEST_ENV: self.fingerprint}
        if self.proxy_root is not None:
            env[PROXY_ENV] = str(self.proxy_root)
        return env

    def command(self, port):
        launcher = self.record["launcher"]
        result = [sys.executable, "-m", MODULES[launcher], "--port", str(port)]
        if launcher == "leastconn":
            result.extend(["--proxy-root", str(self.proxy_root)])
        elif self.workers != 1:
            result.extend(["--workers", str(self.workers)])
        return result

    def gateway_environment(self, supplied):
        env = dict(supplied)
        for name, value in (
            ("KAVACH_BLOCKING_WORKERS", self.blocking_workers),
            ("KAVACH_MAX_IN_FLIGHT", self.record["max_in_flight"]),
        ):
            if name in env and env[name] != str(value):
                raise ValueError(f"{name} conflicts with the pinned deployment.")
            env[name] = str(value)
        return env


def read_deployment(source, description, fingerprint, proxy_root=None):
    source = Path(source).resolve()
    description = Path(description).absolute()
    if not hash_matches(description, fingerprint):
        raise ValueError("Deployment configuration does not match its expected SHA-256.")
    record = json.loads(description.read_bytes(), object_pairs_hook=unique_pairs)
    if not isinstance(record, dict) or set(record) != FIELDS or type(record["schema_version"]) is not int:
        raise ValueError("Invalid deployment description.")
    launcher = record["launcher"]
    commit = record["candidate_commit"]
    if (record["schema_version"] != 1 or not isinstance(launcher, str) or launcher not in MODULES
            or not isinstance(commit, str)
            or not COMMIT.fullmatch(commit) or release_commit(source, commit) != commit
            or (source / ".git").exists() and release_commit(source, "HEAD") != commit
            or source_hash(source) != record["gateway_source_sha256"]):
        raise ValueError("Selected deployment belongs to different gateway source.")
    if not hash_matches(source / ENTRYPOINTS[launcher], record["launcher_sha256"]):
        raise ValueError("Selected deployment launcher fingerprint differs.")
    workers = record["processes_per_instance"]
    blocking = record["blocking_workers_per_process"]
    maximum = record["max_in_flight"]
    if (type(workers) is not int or workers not in (1, 2, 4) or type(blocking) is not int
            or not 1 <= blocking <= 16 or type(maximum) is not int or maximum != 16):
        raise ValueError("Unexpected gateway process, thread or admission limit.")
    files, kit_files = record["proxy_files"], record["proxy_kit_files"]
    if not isinstance(files, dict) or not isinstance(kit_files, dict):
        raise ValueError("Invalid proxy asset inventory.")
    if launcher == "native":
        if files or kit_files or proxy_root:
            raise ValueError("Native deployment does not use proxy assets.")
        return Deployment(description, fingerprint, source, None, record)
    if (workers != 4 or not proxy_root or files != PROXY_RUNTIME_FILES
            or kit_files.get("SHA256SUMS") != PROXY_KIT_SHA256):
        raise ValueError("Least-connections deployment requires four processes and the pinned Debian runtime and kit.")
    manifest = "".join(f"{checksum}  {name}\n" for name, checksum in sorted(kit_files.items()) if name != "SHA256SUMS")
    if digest_bytes(manifest.encode()).hexdigest() != PROXY_KIT_SHA256:
        raise ValueError("Deployment does not enumerate the complete Debian operator kit.")
    proxy_root = Path(proxy_root).resolve()
    for name, checksum in files.items():
        path = proxy_root / artifact_name(name)
        if not path.resolve().is_relative_to(proxy_root) or not hash_matches(path, checksum):
            raise ValueError(f"Proxy asset fingerprint differs for {name}.")
    return Deployment(description, fingerprint, source, proxy_root, record)


def verify_packaged_deployment(artifacts, deployment):
    launcher = ENTRYPOINTS[deployment.record["launcher"]]
    required = {"assets/deployment.json": deployment.fingerprint,
                "source/" + launcher: deployment.record["launcher_sha256"]}
    required.update({"components/haproxy/" + name: checksum
                     for name, checksum in deployment.record["proxy_kit_files"].items()})
    if not all(artifacts.get(name) == checksum for name, checksum in required.items()):
        raise ValueError("Signed archive omitted the selected launcher or its complete redistributable kit.")


def from_environment(source, env=None):
    env = os.environ if env is None else env
    description = env.get(DEPLOYMENT_ENV)
    fingerprint = env.get(DEPLOYMENT_DIGEST_ENV)
    proxy = env.get(PROXY_ENV)
    if description or fingerprint or proxy:
        if not description or not fingerprint:
            raise ValueError("Set both the deployment description and its independent SHA-256 pin.")
        return read_deployment(source, description, fingerprint, proxy)
    return None


def gateway_launch(source, port, env, deployment=None, *, workers=1):
    if deployment is not None:
        if Path(source).resolve() != deployment.source:
            raise ValueError("Cannot apply a deployment description to another source directory.")
        return deployment.command(port), deployment.gateway_environment(env)
    command = [sys.executable, "-m", "kavach_prerouter", "--port", str(port)]
    if workers != 1:
        command.extend(["--workers", str(workers)])
    return command, env


def observed_workers(log, process, deployment, *, offset=0):
    deadline = time.monotonic() + 30
    with log.open(encoding="utf-8") as stream:
        while time.monotonic() < deadline and process.poll() is None:
            stream.seek(offset)
            matches = sorted({int(pid) for pid in SERVER_PROCESS.findall(stream.read())})
            if (len(matches) == deployment.workers
                    and all(Path(f"/proc/{worker}").is_dir() for worker in matches)):
                return matches
            if len(matches) > deployment.workers:
                break
            time.sleep(0.05)
    raise RuntimeError("Gateway did not start the pinned deployment's worker count.")


def verify_instance_observations(capture):
    if "deployment" not in capture:
        return
    deployment = capture["deployment"]
    count = deployment["processes_per_instance"]
    shard = capture["shard"]
    indices = shard["indices"] if "indices" in shard else [shard["index"]]
    instances = capture["gateway_instances"]
    if (type(count) is not int or count not in (1, 2, 4)
            or type(instances) is not int or not 1 <= instances <= 16
            or not indices or len(set(indices)) != len(indices)
            or any(type(index) is not int or not 0 <= index < shard["count"] for index in indices)):
        raise ValueError("Invalid holdout deployment dimensions.")
    lanes = set(range(instances))
    expected = {(index, lane) for index in indices for lane in lanes}
    observed = set()
    worker_sets = {index: set() for index in indices}
    for row in capture["observed_gateway_instances"]:
        pids = row["worker_pids"]
        identity = (row["shard"], row["lane"])
        if (identity not in expected or identity in observed or len(pids) != count
                or any(type(pid) is not int or pid < 1 for pid in pids)
                or len(set(pids)) != count or worker_sets[row["shard"]].intersection(pids)):
            raise ValueError("Gateway worker observations do not match the declared deployment.")
        observed.add(identity)
        worker_sets[row["shard"]].update(pids)
    if observed != expected or capture["gateway_processes_per_instance"] != count:
        raise ValueError("Holdout did not observe every declared gateway instance.")


def launch_arguments(parser):
    parser.add_argument("--deployment-file", type=Path, help="Pinned verified deployment JSON.")
    parser.add_argument("--deployment-sha256", help="Independently obtained deployment SHA-256.")
    parser.add_argument("--proxy-root", type=Path, help="Verified unpacked proxy runtime for least connections.")


def selected(args, source):
    if args.deployment_file or args.deployment_sha256 or args.proxy_root:
        if not args.deployment_file or not args.deployment_sha256:
            raise ValueError("Pass both --deployment-file and --deployment-sha256.")
        return read_deployment(source, args.deployment_file, args.deployment_sha256, args.proxy_root)
    return from_environment(source)


def describe(args):
    source = args.source.resolve()
    commit = release_commit(source, "HEAD")
    proxy_files = {}
    for name in args.proxy_file:
        path = args.proxy_root / artifact_name(name)
        if not path.resolve().is_relative_to(args.proxy_root) or path.is_symlink() or not path.is_file():
            raise ValueError("Proxy runtime files must be canonical regular files.")
        proxy_files[name] = sha256(path)
    record = {
        "schema_version": 1, "candidate_commit": commit, "gateway_source_sha256": source_hash(source),
        "launcher": args.launcher, "launcher_sha256": sha256(source / ENTRYPOINTS[args.launcher]),
        "processes_per_instance": args.gateway_workers, "blocking_workers_per_process": args.blocking_workers,
        "max_in_flight": 16, "proxy_files": proxy_files,
        "proxy_kit_files": proxy_kit_records(args.proxy_kit_manifest) if args.proxy_kit_manifest else {},
    }
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(record, stream, indent=2, sort_keys=True)
        stream.write("\n")
    digest = sha256(args.output)
    read_deployment(source, args.output, digest, args.proxy_root)
    return digest


def verify_lifecycle_deployment(stage):
    source = stage / "extracted/source"
    deployment = from_environment(source)
    if deployment is None:
        raise ValueError("Provide the signed lifecycle deployment.")
    archive = json.loads((stage / "extracted/manifest.json").read_bytes())
    verify_packaged_deployment({entry["path"]: entry["sha256"] for entry in archive["artifacts"]}, deployment)
    return deployment


def record_lifecycle(stage):
    deployment = verify_lifecycle_deployment(stage)
    phase_outputs = (
        "install-egress.json", "fixture-egress.json", "review-egress.json", "recovery-egress.json",
        "upgrade-egress.json", "fixture-observed.json", "review-observed.json", "recovery-test.txt",
        "upgrade-observed.json",
    )
    return {"deployment": deployment.evidence(), "files": {name: sha256(stage / name) for name in phase_outputs}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    plan = commands.add_parser("describe")
    plan.add_argument("--source", type=Path, default=Path.cwd())
    plan.add_argument("--launcher", choices=MODULES, required=True)
    plan.add_argument("--gateway-workers", type=int, choices=(1, 2, 4), required=True)
    plan.add_argument("--blocking-workers", type=int, choices=range(1, 17), required=True)
    plan.add_argument("--proxy-root", type=lambda raw: Path(raw).resolve())
    plan.add_argument("--proxy-kit-manifest", type=Path)
    plan.add_argument("--proxy-file", action="append", default=[], help="Canonical runtime file relative to --proxy-root.")
    plan.add_argument("--output", type=Path, required=True)
    for action in ("verify-packaged", "record-lifecycle"):
        lifecycle = commands.add_parser(action)
        lifecycle.add_argument("--stage", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "describe":
            if args.launcher == "leastconn" and (not args.proxy_root or not args.proxy_file or not args.proxy_kit_manifest):
                parser.error("Pin the private proxy runtime root, required files and Debian kit manifest.")
            print(describe(args))
        elif args.action == "record-lifecycle":
            print(json.dumps(record_lifecycle(args.stage.resolve()), indent=2, sort_keys=True))
        else:
            verify_lifecycle_deployment(args.stage.resolve())
    except (OSError, ValueError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()
