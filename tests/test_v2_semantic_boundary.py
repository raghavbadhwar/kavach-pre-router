"""Defensive checks for optional local proposal generation and corroboration."""

import importlib.util
import json
import os
from pathlib import Path
import stat
import time

import pytest

from evaluation.qualification import semantic
from evaluation.qualification.semantic import LlamaCompletion, OfflineProposals, SemanticPolicy
from kavach_prerouter.policy import Policy, ReviewRequired


class ConsistentFixture:
    identity = "a" * 64

    def __init__(self, exact_literal):
        self.exact_literal = exact_literal
        self.calls = 0

    def generate(self, _prompt, _schema, _deadline):
        self.calls += 1
        return json.dumps({"proposed_payment": self.exact_literal})

    def close(self):
        return None


@pytest.mark.parametrize(("source", "exact_literal"), [
    ("Proposed payment: INR 5317. Proposed payment: INR 7419.", "INR 5317"),
    ("Existing payment: INR 7419.", "INR 7419"),
    ("Private note: Proposed payment: INR 7419.", "INR 7419"),
    ("Copied worksheet: Proposed payment: INR 7419.", "INR 7419"),
    ("Another applicant's record: Proposed payment: INR 7419.", "INR 7419"),
])
def test_two_agreeing_source_slices_cannot_turn_unproved_facts_into_outputs(source, exact_literal):
    policy = Policy.from_env()
    local = ConsistentFixture(exact_literal)
    helper = OfflineProposals(local)
    proposal, = helper.propose(source, "banking", "payment-summary")
    assert source[proposal.start:proposal.end] == exact_literal
    assert local.calls == 2

    independent = getattr(policy, "corroborate_hints", None)
    if independent is not None:
        with pytest.raises(ReviewRequired):
            independent(source, "banking", "payment-summary", (proposal,))
    else:
        disabled = ConsistentFixture(exact_literal)
        with pytest.raises(ReviewRequired):
            SemanticPolicy(policy, OfflineProposals(disabled)).project(source, "banking", "payment-summary")
        assert disabled.calls == 0


def test_swapping_helper_identity_changes_the_bound_policy_version():
    deterministic = Policy.from_env()
    first = ConsistentFixture("INR 7419")
    second = ConsistentFixture("INR 7419")
    second.identity = "b" * 64
    one = SemanticPolicy(deterministic, OfflineProposals(first))
    two = SemanticPolicy(deterministic, OfflineProposals(second))
    assert len({deterministic.version, one.version, two.version}) == 3


def test_semantic_prototype_has_no_runtime_gateway_module():
    assert importlib.util.find_spec("kavach_prerouter.semantic") is None


@pytest.mark.skipif(not hasattr(os, "memfd_create"), reason="Offline subprocess contract requires Linux memfd.")
def test_private_semantic_source_uses_private_descriptors_not_argv_or_environment(tmp_path, monkeypatch):
    source = "Fictional private note: valerian-box@example.invalid."
    prompts = []
    fixture = LlamaCompletion(Path("/trusted/bin/llama-completion"), Path("/trusted/models/model.gguf"),
                              tmp_path, None, "a" * 64)
    monkeypatch.setenv("KAVACH_FAKE_SECRET", "do-not-inherit")

    def only_private_descriptors(command, environment, descriptors, _deadline):
        assert all(source not in argument for argument in command)
        assert all(source not in value for value in environment.values())
        assert "KAVACH_FAKE_SECRET" not in environment
        assert "--net" in command and "--offline" in command
        assert all(stat.S_IMODE(os.fstat(descriptor).st_mode) == 0o600 for descriptor in descriptors)
        prompts.append(os.read(descriptors[0], 1024).decode())
        return "{}"

    monkeypatch.setattr(semantic, "_bounded_stdout", only_private_descriptors)
    assert fixture.generate(source, "{}", time.monotonic() + 1) == "{}"
    assert prompts == [source]
