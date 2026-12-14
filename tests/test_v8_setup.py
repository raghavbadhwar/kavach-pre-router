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


def test_cloud_drafting_policy_is_explicit_exact_and_never_replaces_operator_settings(tmp_path, monkeypatch):
    import json
    from kavach_prerouter.assist_policy import AssistPolicy
    from kavach_prerouter.drafts import templates
    from tests.test_setup_kavach import payload

    folder = tmp_path / "data"
    policy_file = folder / "policy.json"
    monkeypatch.delenv("KAVACH_OPENROUTER_MODEL", raising=False)
    monkeypatch.setenv("KAVACH_OPENROUTER_PROVIDER", "example")
    assert run_setup(tmp_path, "--cloud", "--drafts-only").returncode == 2
    monkeypatch.setenv("KAVACH_OPENROUTER_MODEL", "example/fixture")
    assert run_setup(tmp_path, "--drafts-only").returncode == 2
    assert not folder.exists()
    flags = ("--cloud", "--drafts-only")
    assert run_setup(tmp_path, *flags).returncode == 0
    policy = AssistPolicy.load(policy_file)
    assert not policy.reviewed_text and not policy.tools
    assert policy.cloud_apps == ("personal",) and policy.provider == "example" and policy.model == "example/fixture"
    assert policy.templates == tuple([prompt] for prompt in templates())
    assert policy_file.stat().st_mode & 0o777 == 0o600
    agent = folder / "agent.token"
    assert payload(agent)["policy"] == "CLOUD_ALLOWED"
    assert run_setup(tmp_path, *flags).returncode == 0
    before = agent.read_bytes()
    monkeypatch.setenv("KAVACH_OPENROUTER_MODEL", "other/fixture")
    assert run_setup(tmp_path, *flags).returncode != 0
    assert agent.read_bytes() == before and json.loads(policy_file.read_bytes())["cloud"]["model"] == "example/fixture"


def test_draft_profile_rejects_unknown_route_before_issuing_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv("KAVACH_OPENROUTER_PROVIDER", "example")
    monkeypatch.setenv("KAVACH_OPENROUTER_MODEL", "invalid")
    assert run_setup(tmp_path, "--cloud", "--drafts-only").returncode != 0
    assert not (tmp_path / "data" / "policy.json").exists()
    assert not (tmp_path / "data" / "agent.token").exists()
