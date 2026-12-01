"""Record shareable local benchmark inputs without collecting machine identifiers."""

import argparse
import hashlib
import json
import os
import platform
import re
import sqlite3
import ssl
import subprocess
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def capture_fingerprint(capture):
    """Bind a score to the full capture, independent of JSON formatting or shard row order."""
    rows = sorted(capture["results"], key=lambda row: (row["case_id"], row["task"]))
    encoded = json.dumps({**capture, "results": rows}, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=False, allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def source_hash(root):
    """Hash each sorted repo-relative path, a NUL, and its binary SHA-256."""
    digest = hashlib.sha256()
    for path in sorted((root / "kavach_prerouter").rglob("*.py")):
        relative = path.relative_to(root)
        if "__pycache__" not in relative.parts and path.is_file():
            digest.update(relative.as_posix().encode("utf-8") + b"\0")
            digest.update(bytes.fromhex(sha256(path)))
    return digest.hexdigest()


def release_commit(root, release_base):
    if not (root / ".git").exists() and re.fullmatch(r"[0-9a-f]{40}", release_base):
        return release_base
    result = subprocess.run(
        ["git", "rev-parse", "--verify", "--end-of-options", f"{release_base}^{{commit}}"],
        cwd=root, env={**os.environ, "GIT_NO_LAZY_FETCH": "1"},
        check=True, capture_output=True, text=True,
    )
    commit = result.stdout.strip()
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit):
        raise ValueError("Git returned an unexpected release commit format")
    return commit


def installed_versions(requirements):
    packages = {}
    for line in requirements.read_text(encoding="utf-8").splitlines():
        pin = line.split("#", 1)[0].strip()
        if pin:
            name, _ = pin.split("==", 1)
            try:
                packages[name] = version(name)
            except PackageNotFoundError:
                packages[name] = None
    return packages


def read_quota(directory, cgroup_version):
    try:
        if cgroup_version == 2:
            quota, period = (directory / "cpu.max").read_text().split()
        else:
            quota = (directory / "cpu.cfs_quota_us").read_text().strip()
            period = (directory / "cpu.cfs_period_us").read_text().strip()
        quota_us = None if quota in {"max", "-1"} else int(quota)
        period_us = int(period)
    except (OSError, ValueError):
        return None
    if period_us <= 0 or (quota_us is not None and quota_us <= 0):
        return None
    return {
        "cgroup_version": cgroup_version,
        "quota_us": quota_us,
        "period_us": period_us,
        "quota_cpus": None if quota_us is None else quota_us / period_us,
    }


def cgroup_cpu_quota():
    """Return the tightest visible CPU quota across the process cgroup ancestors."""
    try:
        memberships = Path("/proc/self/cgroup").read_text().splitlines()
    except OSError:
        return None
    mount = Path("/sys/fs/cgroup")
    limits = []
    for line in memberships:
        _, controllers, group = line.split(":", 2)
        relative = Path(group.lstrip("/"))
        if ".." in relative.parts:
            continue
        if not controllers:
            roots, cgroup_version = (mount,), 2
        elif "cpu" in controllers.split(","):
            roots, cgroup_version = (mount / "cpu", mount / "cpu,cpuacct"), 1
        else:
            continue
        for root in roots:
            current = root / relative
            for directory in (current, *current.parents):
                if directory.is_relative_to(root):
                    quota = read_quota(directory, cgroup_version)
                    if quota is not None:
                        limits.append(quota)
    if limits:
        return min(limits, key=lambda item: item["quota_cpus"] or float("inf"))
    return None


def capture(root, release_base):
    return {
        "schema_version": 1,
        "release_base_commit": release_commit(root, release_base),
        "release_base_origin": "local_git" if (root / ".git").exists() else "supplied_for_source_archive",
        "gateway_source_sha256": source_hash(root),
        "runtime": {
            "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version,
            "openssl": ssl.OPENSSL_VERSION,
        },
        "platform": {
            "os": platform.system(),
            "architecture": platform.machine(),
            "logical_cpus": os.cpu_count(),
            "affinity_cpus": len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None,
            "cgroup_cpu": cgroup_cpu_quota(),
        },
        "direct_dependency_versions": installed_versions(root / "requirements.in"),
        "requirements_lock_sha256": sha256(root / "requirements.lock"),
        "corpus_sha256": sha256(root / "evaluation/privacy_cases.json"),
        "fixture_provider": {
            "implementation": "evaluation.synthetic_provider.fixture_provider",
            "transport": "loopback HTTP",
            "model": "kavach-echo",
            "source_sha256": sha256(root / "evaluation/synthetic_provider.py"),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-base", default="HEAD", help="local Git revision of the reference build")
    parser.add_argument("--output", type=Path, help="write JSON to this file instead of stdout")
    args = parser.parse_args()

    try:
        result = json.dumps(capture(ROOT, args.release_base), indent=2, sort_keys=True) + "\n"
        if args.output is not None:
            args.output.write_text(result, encoding="utf-8")
        else:
            print(result, end="")
    except subprocess.CalledProcessError:
        parser.error("could not resolve the release base to a local Git commit")
    except FileNotFoundError:
        parser.error("Git, a benchmark input file, or the output directory is missing")


if __name__ == "__main__":
    main()
