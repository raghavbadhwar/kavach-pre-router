"""Exercise dashboard comparison and evidence handling with synthetic captures."""

from collections import Counter
from copy import deepcopy
import json
import subprocess
import sys

import pytest

from evaluation.industry_dashboard import METRICS, render


def case(identifier, *, sent=1, masks=0, whole=0, industry="healthcare", language="hi"):
    metrics = dict.fromkeys(METRICS, 0)
    metrics.update(
        required_source_occurrences=1, expected_dispatches=1, exact_restorations=sent,
        provider_attempts=sent, blocked_legitimate=1 - sent, full_value_misses=whole,
        neutral_values_examined=sent, neutral_values_retained=sent - masks, false_masks=masks,
        facts_examined=sent, facts_retained=sent,
    )
    return {
        "id": identifier, "industry": industry, "language": language, "entity_class": "person",
        "intended": "dispatch", "metrics": metrics,
        "text": "<script>alert('synthetic specimen')</script>",
    }


def capture(*cases):
    metrics = Counter()
    for row in cases:
        metrics.update(row["metrics"])
    return {
        "schema_version": 1, "fictional_fixtures": True, "profile": "structural", "case_count": len(cases),
        "corpus_sha256": "a" * 64, "candidate_commit": "b" * 40, "gateway_source_sha256": "c" * 64,
        "signed_application_scope": True, "simulated_external_requests": 0, "results": list(cases),
        "metrics": dict(metrics), "raw": "https://example.invalid/capture-private",
    }


def test_dashboard_matches_shuffled_cases_and_omits_specimens():
    first = case("case-private-label", masks=1, whole=1)
    second = case("another-private-label", industry="employee", language="mixed")
    baseline = capture(first, second)
    candidate = capture(second, case("case-private-label"))
    dashboard = render(baseline, candidate)
    assert "Employee · Mixed" in dashboard
    assert "Healthcare · Hindi" in dashboard
    assert '<th scope="row">Whole-value exposures</th><td>1</td><td>0</td>' in dashboard
    assert '<th scope="row">Neutral values masked</th><td>1/2</td><td>0/2</td>' in dashboard
    assert '<span class="improved">-1 · Improved</span>' in dashboard
    assert 'default-src \'none\'' in dashboard
    for private_value in ("<script>", "synthetic specimen", "case-private-label", "example.invalid", "another-private-label"):
        assert private_value not in dashboard


def test_dashboard_omits_retention_delta_when_different_cases_reach_provider():
    baseline = capture(case("one"), case("two", sent=0))
    candidate = capture(case("one", sent=0), case("two"))
    dashboard = render(baseline, candidate)
    assert ('<th scope="row">Required facts retained</th><td>1/1</td><td>1/1</td>'
            '<td><span class="coverage">Coverage changed</span>') in dashboard
    assert '<th scope="row">Exact restorations</th><td>1/2</td><td>1/2</td>' in dashboard


@pytest.mark.parametrize("mutation, expected", [
    ("corpus", "same fictional corpus"),
    ("case", "same fictional corpus"),
    ("metadata", "metadata or expected denominators differ"),
    ("occurrences", "metadata or expected denominators differ"),
    ("annotations", "annotation denominators differ"),
    ("totals", "metrics do not match the case totals"),
    ("non_fictional", "fictional structural capture report"),
    ("invalid_label", "Invalid capture case metadata"),
])
def test_dashboard_rejects_unmatched_or_malformed_evidence(mutation, expected):
    baseline = capture(case("one"))
    candidate = deepcopy(baseline)
    row = candidate["results"][0]
    if mutation == "corpus":
        candidate["corpus_sha256"] = "d" * 64
    elif mutation == "case":
        row["id"] = "different"
    elif mutation == "metadata":
        row["language"] = "en"
    elif mutation == "occurrences":
        row["metrics"]["required_source_occurrences"] += 1
        candidate["metrics"]["required_source_occurrences"] += 1
    elif mutation == "annotations":
        for name in ("neutral_values_examined", "neutral_values_retained"):
            row["metrics"][name] += 1
            candidate["metrics"][name] += 1
    elif mutation == "totals":
        candidate["metrics"]["false_masks"] += 1
    elif mutation == "non_fictional":
        candidate["fictional_fixtures"] = False
    elif mutation == "invalid_label":
        row["industry"] = '<img src="https://example.invalid">'
    with pytest.raises(ValueError, match=expected):
        render(baseline, candidate)


def test_cli_writes_private_report_once(tmp_path):
    evidence = tmp_path / "capture.json"
    evidence.write_text(json.dumps(capture(case("one"))), encoding="utf-8")
    output = tmp_path / "dashboard.html"
    command = [
        sys.executable, "-m", "evaluation.industry_dashboard",
        "--baseline", str(evidence), "--candidate", str(evidence), "--output", str(output),
    ]
    subprocess.run(command, check=True, capture_output=True)
    assert output.stat().st_mode & 0o777 == 0o600
    html = output.read_text(encoding="utf-8")
    assert html.startswith("<!doctype html>")
    assert subprocess.run(command, check=False, capture_output=True).returncode == 2
    assert output.read_text(encoding="utf-8") == html
