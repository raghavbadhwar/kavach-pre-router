"""Keep earlier language families covered while the next holdout remains sealed."""

from collections import Counter
import json
from pathlib import Path

import pytest

from kavach_prerouter.policy import Policy, ReviewRequired


CORPUS = Path(__file__).resolve().parents[1] / "evaluation/qualification"


@pytest.mark.parametrize(("corpus", "previous_exact"), [
    ("v1", {"banking": 150, "legal": 137, "personal": 131}),
    ("v2", {"banking": 150, "legal": 150, "personal": 150}),
    ("v3", {"banking": 150, "legal": 150, "personal": 150}),
])
def test_retired_families_preserve_safe_exact_projections(corpus, previous_exact):
    """These are public regression counts. Blind model utility is measured separately."""
    policy = Policy.from_env()
    exact = Counter()
    for case in json.loads((CORPUS / f"holdout-retired-{corpus}.json").read_text()):
        for task in case["tasks"]:
            domain, name = case["domain"], task["task"]
            try:
                projection = policy.project(case["text"], domain, name)
            except ReviewRequired:
                continue
            assert task["safe_to_automate"], (case["case_id"], name)
            assert json.loads(projection) == task["required_fields"], (case["case_id"], name)
            exact[domain] += 1
    for domain, minimum in previous_exact.items():
        assert exact[domain] >= minimum, (corpus, domain, exact[domain], minimum)
