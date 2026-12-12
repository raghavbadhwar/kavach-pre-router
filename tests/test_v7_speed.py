"""Parity and scope checks for local compact detection optimizations."""
import re
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from kavach_prerouter import assist_context, context_detector, profile_spans
from kavach_prerouter.assist_policy import AssistPolicy
from kavach_prerouter.errors import GatewayError


@pytest.mark.parametrize("terms", [profile_spans.TERMS, context_detector.PHRASES])
def test_factored_patterns_preserve_longest_match_and_unicode_boundaries(terms):
    ordered = sorted(terms, key=lambda term: (-len(term), term))
    reference = re.compile(r"\b(?:" + "|".join(map(re.escape, ordered)) + r")\b", re.I)
    grouped = profile_spans.phrase_pattern(terms)
    text = " / ".join(ordered).upper() + " / AGNOſTIC / xmale / male_ / İGBO"
    assert [m.span() for m in grouped.finditer(text)] == [m.span() for m in reference.finditer(text)]


def test_candidate_filter_keeps_punctuation_in_neighbor_features():
    text = "Éva, _a0. ☀️ ___ 33"
    rows = list(context_detector.features(text))
    candidates = list(context_detector.features(text, candidates_only=True))
    assert len(candidates) < len(rows)
    assert candidates == [row for row in rows if any(c.isalnum() for c in text[slice(*row[0])])]


def test_repeated_context_discovery_is_request_local_and_still_counts_bytes(tmp_path, monkeypatch):
    path = tmp_path / "policy"
    path.write_text('{"schema_version":1,"local_model":"echo","applications":["desk"],"context_memory":true}')
    path.chmod(0o600)
    policy = AssistPolicy.load(path)
    vault = Mock()
    vault.assistant_terms.return_value = ()
    scope = SimpleNamespace(actor="user", policy="ONPREM_ONLY", domain="privacy", task="assist")
    discover = Mock(wraps=assist_context.discover)
    monkeypatch.setattr(assist_context, "discover", discover)
    text = "Patient Zoë Ivy attended a visit."
    for _ in range(2):
        context = assist_context.Context(policy, vault, scope, [text, text], None)
        assert "Zoë Ivy" in context.learned
    assert discover.call_count == 2
    monkeypatch.setattr(assist_context, "MAX_PROMPT_BYTES", 2 * len(text))
    with pytest.raises(GatewayError, match="assist_request_too_large"):
        assist_context.Context(policy, vault, scope, [text, text], None)
