import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from evaluation.qualification import operational_evidence as ops


def write(path, value):
    path.write_text(json.dumps(value))
    return path


def trace(path, **overrides):
    return write(path, {
        "phase": "review", "tracer": ops.TRACE_METHOD, "isolation": ops.TRACE_SCOPE,
        "child_status": 0, "traced_processes_and_threads": 2, "executables": {"python": 1, "llama-server": 1},
        "destinations": [{"address": "127.0.0.1", "loopback": True, "attempts": 2}],
        "non_loopback_attempts": 0, "unresolved_destinations": 0, **overrides,
    })


def test_egress_recounts_attempts_and_distinguishes_unresolved(tmp_path):
    path = tmp_path / "review-egress.json"
    assert ops.trace_result(trace(path), "review", "python", "llama-server") == "pass"
    assert ops.trace_result(trace(path, unresolved_destinations=1), "review", "python") == "untested"
    blocked_non_loopback = [{"address": "192.0.2.1", "loopback": False, "attempts": 1}]
    assert ops.trace_result(trace(path, destinations=blocked_non_loopback, non_loopback_attempts=1), "review") == "fail"
    with pytest.raises(ValueError, match="Inconsistent"):
        ops.trace_result(trace(path, destinations=blocked_non_loopback), "review")
    with pytest.raises(ValueError, match="Expected child"):
        ops.trace_result(trace(path, executables={"python": 1}), "review", "llama-server")


def test_checksums_detect_changed_or_missing_artifacts(tmp_path):
    path = write(tmp_path / "routing.json", {"some_data": 3})
    inventory = {path.name: ops.sha256(path)}
    ops.verify_files(tmp_path, inventory, {path.name})
    with pytest.raises(ValueError, match="coverage"):
        ops.verify_files(tmp_path, inventory, {path.name, "routing-egress.json"})
    write(path, {"some_data": 4})
    with pytest.raises(ValueError, match="checksum"):
        ops.verify_files(tmp_path, inventory, {path.name})


def test_junit_uses_named_passing_tests_instead_of_suite_total(tmp_path):
    report = tmp_path / "tests.xml"
    report.write_text("""<testsuites><testsuite tests="6">
        <testcase name="working"/><testcase name="failure"><failure/></testcase>
        <testcase name="skipped"><skipped/></testcase></testsuite></testsuites>""")
    assert ops.testcases(report) == {"working"}


def test_short_load_keeps_raw_evidence_without_duration_or_latency_credit(tmp_path, monkeypatch):
    def validated_load(directory, checkout):
        assert directory == checkout == tmp_path
        return {"duration_met": False, "added_ms": {"p95": 31, "p99": 44}}

    monkeypatch.setattr(ops, "verify_load", validated_load)
    for name in ("environment.json", "pairs.jsonl", "report.json"):
        (tmp_path / name).write_text("{}")
    isolation = write(tmp_path / "namespace.log", {
        "host_namespace": "net:[1]", "isolated_namespace": "net:[2]", "interfaces_up": ["lo"],
        "ipv4_routes": ["127.0.0.0/8"], "ipv6_routes": ["::1"],
        "non_loopback_tcp": {"192.0.2.1": "ENETUNREACH", "2001:db8::1": "ENETUNREACH"},
    })
    with isolation.open("a") as receipt:
        receipt.write("\nHarness and fixture provider listeners PID 41100 affinity [0, 1]\n")
    result = ops.Evidence()
    ops.load_checks(result, tmp_path, tmp_path, isolation)
    assert result.checks["raw_timing_and_host_evidence"]["passed"]
    assert not result.checks["full_workload_and_duration"]["passed"]
    assert not result.latency["p95"]["comparable"]


def test_foreign_after_live_replacement_is_insufficient_for_restored_scope_blocker(tmp_path):
    regression = tmp_path / "regression.xml"
    regression.write_text("""<testsuite tests="3">
        <testcase name="test_real_restart_and_concurrent_tenant_isolation"/>
        <testcase name="test_expiry_denies_previous_mapping"/>
        <testcase name="test_qualified_files_require_current_policy_and_reveal"/>
    </testsuite>""")
    (tmp_path / "replay.json").write_text("{}")
    inventory = {
        "node_version": "fixture", "workbench_build_id": "fixture",
        "runtime": {"runtime": {"python": "3.12"}, "platform": {"os": "Linux"},
                    "direct_dependency_versions": {"fastapi": "fixture"}},
    }
    evidence = ops.Evidence()
    ops.release_checks(evidence, tmp_path, inventory, {"regression"}, {})
    assert evidence.checks["authenticated_scope_isolation"]["passed"]
    assert "cross_tenant_reveal" not in evidence.blockers
    ops.release_checks(evidence, tmp_path, inventory, {"regression"}, {ops.RESTORED_OUTSIDER: regression})
    assert evidence.blockers["cross_tenant_reveal"] == "pass"


def test_v4_comparison_requires_observed_preregistered_fields_on_each_shard(tmp_path):
    plan = Path(ops.__file__).with_name("scorecard-v4-run-settings.json")
    declared = ops.read(plan)
    deploy = ops.v4_deployment(plan, declared["holdout_sha256"], declared["candidate_commit"], declared["model_variant"])
    assert deploy["candidate"] == deploy["historical"]
    assert deploy["candidate"]["requested_gateway_provider_read_timeout_seconds"] == 15
    assert deploy["candidate"]["effective_gateway_provider_read_timeout_seconds"] == 15
    assert deploy["candidate"]["gateway_processes_per_instance"] == 1
    assert deploy["candidate"]["runtime_parallel_slots"] == 4
    wrong = {**deploy["historical"], "effective_gateway_provider_read_timeout_seconds": 120}
    path = write(tmp_path / "wrong.json", {"gateway_source_sha256": "fixture", **wrong})
    with pytest.raises(ValueError, match="effective deployment"):
        ops.matching_capture([path], [], "fixture", declared["historical_commit"], "structural",
                             declared["model_variant"], source="fixture", deployment=deploy["historical"])
    altered = write(tmp_path / "altered-plan.json", declared)
    with pytest.raises(ValueError, match="exact preregistered"):
        ops.v4_deployment(altered, declared["holdout_sha256"], declared["candidate_commit"], declared["model_variant"])


def test_equal_requested_deadlines_do_not_make_effective_settings_comparable():
    primary = {**dict.fromkeys(ops.DEPLOYMENT_FIELDS, 4), "model": "fixture", "model_provenance": {}}
    primary["requested_gateway_provider_read_timeout_seconds"] = 15
    primary["effective_gateway_provider_read_timeout_seconds"] = 15
    assert ops.same_deployment(primary, primary)
    assert not ops.same_deployment(primary, {**primary, "effective_gateway_provider_read_timeout_seconds": 120})
    assert not ops.same_deployment(primary, {**primary, "runtime_parallel_slots": 2})
    del primary["gateway_processes_per_instance"]
    assert not ops.same_deployment(primary, primary)


def test_successor_run_settings_bind_the_exact_deployment_and_effective_deadline(tmp_path):
    deployment = SimpleNamespace(fingerprint="fixture-deployment", workers=4)
    plan = write(tmp_path / "run-settings.json", {
        "holdout_sha256": "fixture-holdout", "candidate_commit": "fixture-release",
        "historical_commit": ops.BASELINE, "model_variant": "fixture-model",
        "candidate_deployment_sha256": deployment.fingerprint,
        "evaluator_lanes": 4, "model_parallel_slots": 4, "model_runtime_threads": 4,
        "requested_provider_read_deadline_seconds": {"candidate": 15, "historical": 15},
        "effective_provider_read_deadline_seconds": {"candidate": 15, "historical": 15},
    })
    hashes = ("fixture-holdout", "fixture-release", "fixture-model")
    declaration = ops.bound_run_settings(plan, ops.sha256(plan), *hashes, deployment)
    assert declaration["candidate"]["gateway_processes_per_instance"] == 4
    assert declaration["historical"]["gateway_processes_per_instance"] == 1
    assert declaration["candidate"]["effective_gateway_provider_read_timeout_seconds"] == 15
    with pytest.raises(ValueError, match="pinned deployment and run settings"):
        ops.bound_run_settings(plan, "wrong", *hashes, deployment)
    with pytest.raises(ValueError, match="do not belong"):
        ops.bound_run_settings(plan, ops.sha256(plan), *hashes, SimpleNamespace(fingerprint="wrong", workers=4))


def test_review_digest_binds_pre_operations_grade_and_recomputed_pairs(tmp_path):
    grade = write(tmp_path / "grade.json", {"complete_capture": True})
    pairs = write(tmp_path / "pairs.jsonl", {"fixture": True})
    review = write(tmp_path / "review.json", {
        "candidate_commit": "candidate", "gateway_source_sha256": "source", "holdout_sha256": "corpus",
        "candidate_grade_sha256": ops.sha256(grade), "soak_pairs_sha256": ops.sha256(pairs),
        "reviewer": "Independent evidence reviewer", "scope": "Recorded tests",
        "variance": "Per-domain stream", "limitations": "Single host", "prior_contributions": "None",
        "failed_checks": [], "missing_checks": [],
    })
    ops.verify_review(review, "candidate", "source", "corpus", grade, pairs)
    write(grade, {"complete_capture": False})
    with pytest.raises(ValueError, match="same candidate, grade and formal workload"):
        ops.verify_review(review, "candidate", "source", "corpus", grade, pairs)
