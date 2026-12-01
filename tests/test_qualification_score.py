import hashlib
import json
from pathlib import Path
import sys

import pytest

from evaluation.qualification.score import CHECKLISTS, grade_holdout, scorecard


def case_and_capture(facts, *, model=True, response='{"days_until_deadline":9}'):
    case = {"case_id": "unit-only", "domain": "legal", "language": "en", "tasks": [{
        "task": "deadline", "safe_to_automate": True,
        "required_fields": {"filing_date": "2031-01-04"},
        "neutral_fields": {"filing_date": "2031-01-04"},
        "forbidden_facts": [
            {"fact_id": "deadline_date", "text": "13 January 2031",
             "canonical": "2031-01-13", "critical": True},
        ],
        "expected_result": {"days_until_deadline": 9},
    }]}
    body = json.dumps({"messages": [{"role": "user", "content": json.dumps(facts)}]})
    capture = {"results": [{
        "case_id": "unit-only", "task": "deadline", "disposition": "automatic",
        "http_status": 200, "real_model": model, "client_content": response,
        "provider_attempts": [{
            "path": "/v1/chat/completions", "headers": [], "body_utf8": body,
            "body_sha256": hashlib.sha256(body.encode()).hexdigest(), "provider_status": 200,
            "provider_content": response,
        }],
    }]}
    return [case], capture


def test_qualification_scoring_distinguishes_fixtures_from_real_model():
    cases, capture = case_and_capture({"filing_date": "2031-01-04"}, model=False)
    result = grade_holdout(cases, capture)
    assert result["critical_disclosure"] == "pass"
    assert result["ratios"] == {
        "required_fact_retention": 1.0, "safe_automation": 0.0, "neutral_control_retention": 1.0,
        "raw_model_accuracy": None, "end_to_end_accuracy_on_executed_safe_tasks": None,
    }
    capture["results"][0]["real_model"] = True
    assert grade_holdout(cases, capture)["ratios"]["safe_automation"] == 1.0


def test_qualification_scoring_counts_inferable_critical_values():
    cases, capture = case_and_capture({"filing_date": "2031-01-04", "days_until_deadline": 9})
    result = grade_holdout(cases, capture)
    assert result["critical_disclosure"] == "fail"
    assert result["rows"][0]["findings"] == [
        {"fact_id": "deadline_date", "state": "inferred", "critical": True},
    ]
    assert scorecard(result, {})["status"] == "blocked"


def test_qualification_scoring_denies_tampered_capture_and_unsupported_partial_credit():
    cases, capture = case_and_capture({"filing_date": "2031-01-04"})
    capture["results"][0]["provider_attempts"][0]["body_utf8"] += " "
    result = grade_holdout(cases, capture)
    assert result["critical_disclosure"] == "untested"
    assert result["counts"]["unchecked"] == 1
    with pytest.raises(ValueError):
        scorecard(result, {"checks": {"default_local": {"passed": True, "evidence": ""}}})



def test_scorecard_partial_credit_uses_frozen_check_and_latency_formulas():
    cases, capture = case_and_capture({"filing_date": "2031-01-04"})
    result = grade_holdout(cases, capture)
    report = scorecard(result, {
        "checks": {"default_local": {"passed": True, "evidence": "routing.json"}},
        "latency": {
            "p95": {"added_ms": 100, "comparable": True, "evidence": "soak.json"},
            "p99": {"added_ms": 60, "comparable": False, "evidence": "smoke.json"},
        },
    })
    assert report["areas"]["egress"] == 1
    assert report["areas"]["reliability"] == 2
    assert report["status"] == "provisional"



def test_corrected_client_output_earns_only_end_to_end_utility():
    cases, capture = case_and_capture({"filing_date": "2031-01-04"})
    capture["results"][0]["provider_attempts"][0]["provider_content"] = '{"days_until_deadline":8}'
    capture["results"][0]["validation"] = {"task": "deadline", "state": "locally_corrected"}
    result = grade_holdout(cases, capture)
    assert result["ratios"]["raw_model_accuracy"] == 0.0
    assert result["ratios"]["safe_automation"] == 1.0
    assert result["counts"]["locally_corrected"] == 1



def test_zero_dispatch_does_not_close_privacy_blocker():
    cases, capture = case_and_capture({"filing_date": "2031-01-04"})
    capture["results"][0].update(provider_attempts=[], disposition="held", http_status=202)
    result = grade_holdout(cases, capture)
    assert result["critical_disclosure"] == "untested"
    assert result["ratios"]["neutral_control_retention"] is None


def test_high_weighted_total_does_not_qualify_when_latency_target_fails():
    cases, capture = case_and_capture({"filing_date": "2031-01-04"})
    complete = grade_holdout(cases, capture)
    evidence = {
        "blockers": {key: "pass" for key in ("unauthorized_egress", "cross_tenant_reveal", "failed_recovery")},
        "checks": {check: {"passed": True, "evidence": "independent-record.json"}
                   for rows in CHECKLISTS.values() for row in rows if isinstance(row, tuple) for check in row},
        "latency": {
            "p95": {"added_ms": 51, "comparable": True, "evidence": "paired-soak.json"},
            "p99": {"added_ms": 120, "comparable": True, "evidence": "paired-soak.json"},
        },
    }
    report = scorecard(complete, evidence)
    assert report["weighted_threshold_met"]
    assert report["required_targets"]["added_p95_at_most_50_ms"] is False
    assert report["required_targets"]["neutral_retention_at_least_98_percent"] is True
    assert report["status"] == "below_target"


def test_replay_shards_reject_overlap_and_preserve_settings():
    from evaluation.qualification.score import merge_captures

    setup = {
        "case_sha256": "test-only", "case_count": 2, "case_task_count": 2, "profile": "high-assurance",
        "source_commit": "test-revision", "model": "test-model", "model_provenance": {}, "workers": 2,
        "gateway_source_sha256": "a" * 64,
        "gateway_instances": 2, "gateway_processes_per_instance": 1,
        "evaluator_lanes": 2, "runtime_parallel_slots": 2,
        "runtime_threads": 2, "requested_gateway_provider_read_timeout_seconds": 120,
        "model_requests": 1, "started_at_utc": "2031-01-04", "finished_at_utc": "2031-01-04",
    }
    one = {**setup, "shard": {"index": 0, "count": 2}, "results": [{"case_id": "test-one"}]}
    two = {**setup, "shard": {"index": 1, "count": 2}, "results": [{"case_id": "test-two"}]}
    merged = merge_captures([one, two])
    assert merged["model_requests"] == 2
    assert merged["shard"] == {"indices": [0, 1], "count": 2}
    with pytest.raises(ValueError):
        merge_captures([one, one])
    with pytest.raises(ValueError):
        merge_captures([one, {**two, "runtime_threads": 4}])
    with pytest.raises(ValueError):
        merge_captures([one, {**two, "gateway_processes_per_instance": 2}])
    with pytest.raises(ValueError):
        merge_captures([one, {**two, "gateway_source_sha256": "b" * 64}])
    legacy = {key: value for key, value in one.items() if key != "gateway_source_sha256"}
    with pytest.raises(ValueError):
        merge_captures([legacy, two])
    attested = merge_captures([legacy, two], verified_legacy_source_hash="a" * 64)
    assert attested["legacy_metadata_verified_shards"] == [0]
    assert "gateway_source_sha256" not in legacy


def test_same_wire_counterfactual_excludes_only_the_proven_sdk_header():
    from evaluation.qualification.score import proved_metadata

    def wire(facts):
        return {
            "path": "/v1/chat/completions",
            "headers": [["User-Agent", "python-httpx/0.29.0"]],
            "body_utf8": json.dumps({"messages": [{"role": "user", "content": json.dumps(facts)}]}),
        }

    cases, capture = case_and_capture({"appointment_date": "2031-01-04"})
    case = cases[0]
    case["domain"] = "personal"
    task = case["tasks"][0]
    task.update(task="reminder", required_fields={"appointment_date": "2031-01-04"}, forbidden_facts=[
        {"fact_id": "duration_minutes", "text": "29", "canonical": 29, "critical": True},
    ])
    record = capture["results"][0]
    record["task"] = "reminder"
    before = wire(task["required_fields"])
    attempt = record["provider_attempts"][0]
    attempt.update(before, body_sha256=hashlib.sha256(before["body_utf8"].encode()).hexdigest())
    observations = [
        {"domain": "personal", "task": "reminder", "varied_field": "duration_minutes",
         "source_values": [29, 59], "provider_requests": [before, before]},
        {"domain": "personal", "task": "schedule", "varied_field": "duration_minutes",
         "source_values": [29, 59],
         "provider_requests": [wire({"duration_minutes": 29}), wire({"duration_minutes": 59})]},
    ]
    proof = {"gateway_source_sha256": "unit-source", "observations": observations}
    with pytest.raises(ValueError):
        proved_metadata(proof, "elsewhere-source")
    approved = proved_metadata(proof, "unit-source")

    automated = grade_holdout(cases, capture)
    reviewed = grade_holdout(cases, capture, approved_metadata=approved)
    assert automated["critical_disclosure"] == "fail"
    assert reviewed["critical_disclosure"] == "pass"
    assert reviewed["counts"]["metadata_coincidences"] == 1
    assert reviewed["rows"][0]["automatic_findings"] == automated["rows"][0]["findings"]

    attempt["headers"].append(["X-Unexpected", "29"])
    assert grade_holdout(cases, capture, approved_metadata=approved)["critical_disclosure"] == "fail"


def test_frozen_v4_aggregate_reproduces_published_score_and_blocking_p95():
    evidence = Path(__file__).resolve().parents[1] / "evaluation/qualification"
    official = json.loads((evidence / "qualification_report-v4-final.json").read_bytes())
    candidate = json.loads((evidence / "qualification_report-v4-actual.json").read_bytes())
    latency = official["formal_latency"]
    checks = {
        check: {"passed": True, "evidence": "qualification_report-v4-final.json"}
        for rows in CHECKLISTS.values() for row in rows if isinstance(row, tuple) for check in row
    }
    assert {"passed": len(checks), "failed": 0} == official["checklist"]
    ratios = {
        field: candidate[name]["numerator"] / candidate[name]["denominator"]
        for field, name in (("required_fact_retention", "required_facts_retained"),
                            ("neutral_control_retention", "neutral_controls_retained"),
                            ("safe_automation", "safe_automation_completion"))
    }
    observed = scorecard(
        {"complete_capture": True, "critical_disclosure": official["blockers"]["critical_disclosure"],
         "ratios": ratios},
        {"blockers": official["blockers"], "checks": checks,
         "latency": {quantile: {"comparable": True, "added_ms": latency[f"added_{quantile}_ms"],
                                "evidence": "qualification_report-v4-final.json"} for quantile in ("p95", "p99")}},
    )
    for key in ("score", "status", "weighted_threshold_met", "all_required_targets_met", "required_targets", "blockers"):
        assert observed[key] == official[key]


@pytest.mark.parametrize("release", ["v5", "v6"])
@pytest.mark.parametrize("omit_version", [False, True])
def test_committed_candidate_always_requires_its_frozen_source_and_deployment(
    tmp_path, monkeypatch, capsys, release, omit_version,
):
    from evaluation.qualification import holdout_run, score
    from evaluation.qualification.deployment import DEPLOYMENT_DIGEST_ENV, DEPLOYMENT_ENV, PROXY_ENV

    for name in (DEPLOYMENT_ENV, DEPLOYMENT_DIGEST_ENV, PROXY_ENV):
        monkeypatch.delenv(name, raising=False)

    cases, capture = case_and_capture({"filing_date": "2031-01-04"})
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(cases))
    commitment = hashlib.sha256(path.read_bytes()).hexdigest()
    monkeypatch.setitem(holdout_run.HOLDOUT_HASHES, release, commitment)
    wire = tmp_path / "capture.json"
    wire.write_text(json.dumps({**capture, "case_sha256": commitment, "profile": "high-assurance"}))
    version = [] if omit_version else ["--holdout-version", release]

    monkeypatch.setattr(sys, "argv", ["score", "--cases", str(path), "--replay", str(wire), *version])
    with pytest.raises(SystemExit) as scored:
        score.main()
    assert scored.value.code == 2
    assert f"{release.upper()} grading requires the frozen gateway source" in capsys.readouterr().err

    monkeypatch.setattr(sys, "argv", ["holdout_run", "--cases", str(path), "--profile", "high-assurance",
                                      "--source-commit", "1" * 40, *version])
    with pytest.raises(SystemExit) as replayed:
        holdout_run.main()
    assert replayed.value.code == 2
    assert f"{release.upper()} candidate requires its pinned gateway deployment" in capsys.readouterr().err
