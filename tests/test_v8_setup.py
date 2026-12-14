"""Detector setup must verify both models, reuse staged files and preserve a selected pair."""
from dataclasses import replace
import hashlib
import io
import os
from pathlib import Path
import sys

import pytest

from evaluation import stage_local_ner
from tests.test_agent_setup import run_setup


@pytest.mark.parametrize("flags", [
    ("--gliner-assets", "solo"), ("--with-hybrid-ner", "--with-gliner"),
    ("--with-hybrid-ner",), ("--ner-assets", "a\nb"),
    ("--ner-assets", "shared", "--gliner-assets", "./shared"),
])
def test_ambiguous_selections_fail_before_writes(tmp_path, flags):
    result = run_setup(tmp_path, *flags)
    assert result.returncode == 2
    assert not (tmp_path / "data").exists()


def test_staged_models_are_reused_only_if_verified(tmp_path, monkeypatch):
    blobs = {"model_quantized.onnx": b"example model", "tokenizer.json": b"example tokenizer"}
    digests = [hashlib.sha256(v).hexdigest() for v in blobs.values()]
    fake = replace(stage_local_ner.MODELS["compact"], weights=digests[0], tokenizer=digests[1])
    monkeypatch.setitem(stage_local_ner.MODELS, "compact", fake)
    monkeypatch.setattr(sys, "argv", ["stage", str(tmp_path), "--profile", "compact"])
    requests = []

    def download(url, timeout):
        name = url.split("/")[-1]
        requests.append(name)
        return io.BytesIO(blobs[name])

    monkeypatch.setattr(stage_local_ner, "urlopen", download)
    stage_local_ner.main()
    assert requests == list(blobs)
    requests.clear()
    stage_local_ner.main()
    assert not requests
    (tmp_path / "tokenizer.json").write_bytes(b"broken")
    stage_local_ner.main()
    assert requests == ["tokenizer.json"]
    assert (tmp_path / "tokenizer.json").read_bytes() == blobs["tokenizer.json"]


def test_paired_setup_rotation_and_atomic_selection(tmp_path):
    compact = os.getenv("KAVACH_TEST_COMPACT_DIR")
    gliner = os.getenv("KAVACH_TEST_GLINER_DIR")
    if not compact or not gliner:
        pytest.skip("both optional profiles required")
    result = run_setup(tmp_path, "--ner-assets", compact, "--gliner-assets", gliner)
    assert result.returncode == 0, result.stderr
    path = tmp_path / "data" / "ner-assets.path"
    expected = [str(Path(p).resolve()) for p in (compact, gliner)]
    assert path.read_text().splitlines() == expected
    assert not (path.stat().st_mode & 0o077)
    assert run_setup(tmp_path).returncode == 0
    assert path.read_text().splitlines() == expected
    rejected = run_setup(tmp_path, "--ner-assets", gliner, "--gliner-assets", compact)
    assert rejected.returncode != 0 and path.read_text().splitlines() == expected
    assert run_setup(tmp_path, "--ner-assets", compact).returncode == 0
    assert path.read_text().splitlines() == expected[:1]
