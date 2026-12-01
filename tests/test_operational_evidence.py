import json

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
