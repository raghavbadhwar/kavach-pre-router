import hashlib
import json

import pytest

from evaluation.qualification.score import grade_holdout, scorecard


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
