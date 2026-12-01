"""Resolve frozen holdouts from public commitment files without reading held data."""

from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

from evaluation.qualification.deployment import unique_pairs


SCORECARD_SHA256 = "08a660f1140c9942ba3e4fbce9c8a1c8c2231c0a96df439d601324c72ba1cd57"
HISTORICAL_HASHES = {
    "v1": "8c7d5d6bbcce3f59f55d1860cb7e23a7e85928359c381ca6065a72ecfd544ea9",
    "v2": "dc15c758db58faf40308f3e1444ffd5c820d78936a125003e2be0fb66d4a0848",
    "v3": "79e4bbcefee1d11830028d5c4362dc0aa4c232862e7e468a7fa1e7c2bdaf2943",
    "v4": "ba184b4a4751f8b487b5cf828d6f258eba45bd0d248e3177fbd93cb4b5f25948",
    "v5": "352796ed2d7ceb9a7a63cc325bb72fa972e8b89ff9a1e30865ea52f190bb0bcd",
    "v6": "277288f2a0f34b8da89f6588d95c21daa2eca087d41d7a65dd26c3dd2a4ee9a7",
}
COMMITMENT_NAME = re.compile(r"holdout_commitment-(v([1-9][0-9]*))\.json\Z")
SHA256 = re.compile(r"[0-9a-f]{64}\Z")


def git_bytes(root, *command):
    return subprocess.check_output(["git", "-C", str(root), *command], stderr=subprocess.DEVNULL)


def committed_bytes(root, path, revision):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Public holdout commitments must be regular files.")
    raw = path.read_bytes()
    if revision:
        relative = path.relative_to(root).as_posix()
        result = subprocess.run(["git", "-C", str(root), "show", f"{revision}:{relative}"],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False)
        if result.returncode or result.stdout != raw:
            raise ValueError(f"Public holdout commitment is not the committed file: {relative}.")
    # Source archives must already have passed the signed-tree verification.
    return raw


def future_commitments(directory):
    root = directory.parent.parent
    cases, records = {}, {}
    names = {path.name for path in directory.glob("holdout_commitment-v*.json")}
    revision = None
    if (root / ".git").exists():
        revision = git_bytes(root, "rev-parse", "HEAD").decode().strip()
        folder = directory.relative_to(root).as_posix()
        names.update(git_bytes(root, "ls-tree", "-z", "--name-only", f"{revision}:{folder}").decode().split("\0"))
    for name in sorted(names):
        match = COMMITMENT_NAME.fullmatch(name)
        if not match or int(match[2]) < 7:
            continue
        raw = committed_bytes(root, directory / name, revision)
        record = json.loads(raw, object_pairs_hook=unique_pairs)
        release = match[1]
        expected = {"schema_version": int(match[2]), "documents": 300, "paired_task_operations": 600,
                    "eligible_operations": 450}
        if not isinstance(record, dict):
            raise ValueError(f"Public holdout commitment must be a JSON object: {name}.")
        digest = record.get("holdout_sha256")
        sealed_digest = record.get("sealed_sha256")
        if (record.get("status") != "sealed" or record.get("scorecard_sha256") != SCORECARD_SHA256
                or any(type(record.get(key)) is not int or record[key] != number for key, number in expected.items())
                or not isinstance(digest, str) or not SHA256.fullmatch(digest)
                or not isinstance(sealed_digest, str) or not SHA256.fullmatch(sealed_digest)):
            raise ValueError(f"Public holdout commitment does not meet the frozen contract: {name}.")
        if digest in HISTORICAL_HASHES.values() or digest in cases.values():
            raise ValueError(f"A public holdout commitment repeats an existing corpus: {name}.")
        cases[release] = digest
        records[release] = sha256(raw).hexdigest()
    return cases, records


_FUTURE_HASHES, FUTURE_COMMITMENT_HASHES = future_commitments(Path(__file__).resolve().parent)
HOLDOUT_HASHES = {**HISTORICAL_HASHES, **_FUTURE_HASHES}
DEPLOYMENT_BOUND_HOLDOUTS = frozenset(HOLDOUT_HASHES) - {"v1", "v2", "v3", "v4"}


def holdout_version(digest, requested=None, *, require_commitment=False):
    if requested:
        if requested not in HOLDOUT_HASHES or digest != HOLDOUT_HASHES[requested]:
            raise ValueError("The holdout checksum does not match its selected frozen commitment.")
        return requested
    observed = next((name for name, checksum in HOLDOUT_HASHES.items() if digest == checksum), None)
    if require_commitment and observed is None:
        raise ValueError("The holdout checksum does not match a frozen commitment.")
    return observed
