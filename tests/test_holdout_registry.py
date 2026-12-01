from hashlib import sha256
import json
import subprocess

import pytest

from evaluation.qualification import holdout_registry as registry


def git(root, *args):
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def commit(root):
    git(root, "add", ".")
    git(root, "-c", "user.name=Registry test", "-c", "user.email=test@example.invalid",
        "commit", "--no-gpg-sign", "-m", "Synthetic public metadata")


def public_commitment(tmp_path):
    folder = tmp_path / "evaluation" / "qualification"
    folder.mkdir(parents=True)
    path = folder / "holdout_commitment-v7.json"
    record = {"schema_version": 7, "status": "sealed", "scorecard_sha256": registry.SCORECARD_SHA256,
              "documents": 300, "paired_task_operations": 600, "eligible_operations": 450,
              "holdout_sha256": sha256(b"synthetic future corpus").hexdigest(),
              "sealed_sha256": sha256(b"synthetic future seal").hexdigest()}
    return path, record


def test_future_public_registration_reads_tracked_blob_and_detects_deleted_or_dirty_files(tmp_path, monkeypatch):
    path, record = public_commitment(tmp_path)
    git(tmp_path, "init")
    (path.parent / "scorecard.md").write_text("Fixture tracked before future metadata")
    commit(tmp_path)
    assert registry.future_commitments(path.parent) == ({}, {})
    raw = json.dumps(record).encode()
    path.write_bytes(raw)
    with pytest.raises(ValueError, match="not the committed file"):
        registry.future_commitments(path.parent)
    commit(tmp_path)
    cases, files = registry.future_commitments(path.parent)
    assert cases == {"v7": record["holdout_sha256"]}
    assert files == {"v7": sha256(raw).hexdigest()}
    monkeypatch.setitem(registry.HOLDOUT_HASHES, "v7", cases["v7"])
    assert registry.holdout_version(cases["v7"], require_commitment=True) == "v7"
    assert registry.holdout_version(cases["v7"], "v7") == "v7"
    path.write_bytes(raw + b"\n")
    with pytest.raises(ValueError, match="not the committed file"):
        registry.future_commitments(path.parent)
    path.unlink()
    with pytest.raises(ValueError, match="regular files"):
        registry.future_commitments(path.parent)


@pytest.mark.parametrize("replacement,pattern", [
    ({"eligible_operations": 451}, "frozen contract"),
    ({"scorecard_sha256": "1" * 64}, "frozen contract"),
    ({"holdout_sha256": registry.HOLDOUT_HASHES["v6"]}, "repeats an existing corpus"),
])
def test_future_archived_public_registration_rejects_changed_score_contract(tmp_path, replacement, pattern):
    path, record = public_commitment(tmp_path)
    path.write_text(json.dumps({**record, **replacement}))
    with pytest.raises(ValueError, match=pattern):
        registry.future_commitments(path.parent)
