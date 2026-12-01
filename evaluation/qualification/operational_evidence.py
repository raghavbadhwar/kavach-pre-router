"""Assemble scorecard checks from revision-bound, independently checked artifacts."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import ipaddress
import json
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET

from evaluation.capture_environment import capture_fingerprint, sha256, source_hash
from evaluation.qualification.deployment import launch_arguments, selected, verify_packaged_deployment
from evaluation.qualification.model import asset_records
from evaluation.qualification.pack import verify_archive
from evaluation.qualification.pack_delivery import ARCHIVE
from evaluation.qualification.release_replay import BASELINE, revision, save
from evaluation.qualification.holdout_registry import DEPLOYMENT_BOUND_HOLDOUTS, FUTURE_COMMITMENT_HASHES, HOLDOUT_HASHES
from evaluation.qualification.score import grade_holdout, merge_captures, proved_metadata
from evaluation.qualification.sign import verify_signature
from evaluation.qualification.verify_load import ensure, verify as verify_load
from kavach_prerouter.adviser import validate_decisions_payload
from kavach_prerouter.observability import _EVENTS, _ROUTES


TRACE_METHOD = "strace -ff, all child socket syscalls, payload strings omitted"
TRACE_SCOPE = {"separate_network_namespace": True, "interfaces": ["lo"], "default_routes": 0}
ROUTING = {
    "local_success": ("default_local", {200}, 1, 0),
    "local_outage": ("provider_outage", {502, 503}, 1, 0),
    "invalid_policy": ("invalid_policy", {401, 403}, 0, 0),
    "redirect": ("upstream_redirect", {502, 503}, 1, 0),
    "missing_permission": (None, {403}, 0, 0),
    "expanded_projection": ("closed_projection_denial", {400, 403}, 0, 0),
    "closed_projection": ("allowed_projection_capture", {200}, 0, 1),
}
RESTORED_OUTSIDER = "test_clean_restored_state_does_not_reveal_to_another_tenant"
FILE_EXPIRY = "test_clean_restored_files_expire"
ONLINE_RECOVERY = "test_old_review_snapshot_cannot_repeat_after_storage_rotation"
V4_SETTINGS_SHA256 = "79629cd421a4b2df86be803294e1ccb59d5c51b0ce1dc8df2149badebfd88494"
DEPLOYMENT_FIELDS = (
    "workers", "evaluator_lanes", "gateway_instances", "gateway_processes_per_instance",
    "runtime_parallel_slots", "runtime_threads", "requested_gateway_provider_read_timeout_seconds",
    "effective_gateway_provider_read_timeout_seconds",
)


def strict_object(pairs):
    result = dict(pairs)
    ensure(len(result) == len(pairs), "An evidence object repeats a JSON key.")
    return result


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=strict_object)


def digest_reference(*paths):
    return " | ".join(f"{path.resolve()} sha256={sha256(path)}" for path in paths)


def verify_files(root, declared, expected):
    ensure(set(declared) == set(expected), "Evidence file coverage differs from the runner's contract.")
    for name, digest in declared.items():
        path = root / name
        ensure(path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(root.resolve())
               and sha256(path) == digest,
               f"Evidence checksum does not match {name}.")


def trace_result(path, phase, *executables):
    record = read(path)
    ensure(record["phase"] == phase and record["tracer"] == TRACE_METHOD and record["isolation"] == TRACE_SCOPE
           and record["isolation"]["separate_network_namespace"] is True
           and type(record["isolation"]["default_routes"]) is int and type(record["child_status"]) is int,
           f"Missing independent network isolation proof for {phase}.")
    ensure(type(record["traced_processes_and_threads"]) is int and record["traced_processes_and_threads"] > 0
           and all(record["executables"].get(name, 0) > 0 for name in executables),
           f"Expected child processes absent from {phase}.")
    non_loopback = 0
    for destination in record["destinations"]:
        address = ipaddress.ip_address(destination["address"])
        mapped = getattr(address, "ipv4_mapped", None)
        loopback = (mapped or address).is_loopback
        attempts = destination["attempts"]
        ensure(type(attempts) is int and attempts > 0 and destination["loopback"] is loopback,
               f"Invalid socket observation for {phase}.")
        non_loopback += 0 if loopback else attempts
    ensure(type(record["non_loopback_attempts"]) is int and record["non_loopback_attempts"] == non_loopback
           and type(record["unresolved_destinations"]) is int and record["unresolved_destinations"] >= 0,
           f"Inconsistent attempted-connection count for {phase}.")
    if non_loopback:
        return "fail"
    return "pass" if record["child_status"] == 0 and not record["unresolved_destinations"] else "untested"


def testcases(path):
    report = ET.parse(path).getroot()
    suites = [report] if report.tag == "testsuite" else report.findall("./testsuite")
    pending = {"skipped", "error", "failure"}
    # Pytest includes some successful subtests in the suite count without
    # serializing each as a testcase. Only explicitly named cases earn credit.
    ensure(suites and all(int(suite.attrib["tests"]) >= len(suite.findall("./testcase")) for suite in suites),
           "Invalid JUnit suite or test count.")
    return {
        item.attrib["name"].split("[", 1)[0]
        for suite in suites for item in suite.findall("./testcase")
        if not {element.tag for element in item} & pending
    }


class Evidence:
    def __init__(self):
        self.checks = {}
        self.blockers = {}
        self.latency = {}

    def check(self, name, passed, *paths):
        self.checks[name] = {"passed": bool(passed), "evidence": digest_reference(*paths)}

    def result(self):
        return {"checks": self.checks, "blockers": self.blockers, "latency": self.latency}


def bind_replay(directory, checkout, candidate, fingerprint, workbench, deployment=None):
    journal_path = directory / "replay.json"
    journal = read(journal_path)
    inputs = journal["inputs"]
    ensure(inputs["commits"] == {"gateway": candidate, "baseline": BASELINE, "workbench": revision(workbench)}
           and inputs["runner_sha256"] == sha256(checkout / "evaluation/qualification/release_replay.py")
           and inputs["runtime"]["gateway_source_sha256"] == fingerprint
           and inputs["runtime"]["release_base_commit"] == candidate
           and inputs["runtime"]["requirements_lock_sha256"] == sha256(checkout / "requirements.lock"),
           "Release replay was collected at a different revision or source fingerprint.")
    ensure(inputs.get("deployment") == (deployment.evidence() if deployment else None),
           "Release replay used a different selected gateway deployment.")
    phases = {"maskflow": [], "regression": ["regression.xml"]}
    for phase in ("routing", "workbench", "recovery", "upgrade", "review"):
        phases[phase] = [phase + (".xml" if phase == "recovery" else ".json"), phase + "-egress.json"]
    complete = set()
    for phase, required in phases.items():
        entry = journal["steps"].get(phase)
        if entry and entry["status"] == "passed":
            ensure(entry["returncode"] == 0 and entry["command"] and entry["finished"] > entry["started"],
                   f"Incomplete replay status for {phase}.")
            verify_files(directory, entry["files"], [f"{phase}.log", *required])
            complete.add(phase)
    return inputs, complete


def routing_checks(evidence, directory):
    path = directory / "routing.json"
    result = read(path)
    ensure(result["profile"] == "structural", "Routing replay uses a different trust profile.")
    scenarios = {row["scenario"]: row for row in result["scenarios"]}
    ensure(len(scenarios) == len(result["scenarios"]) and set(scenarios) == set(ROUTING),
           "Routing scenarios are missing or repeated.")
    for scenario, (check, statuses, local, external) in ROUTING.items():
        row = scenarios[scenario]
        ensure(all(type(row[key]) is int and row[key] >= 0
                   for key in ("http_status", "local_calls", "simulated_external_calls")),
               f"Invalid destination counters for {scenario}.")
        passed = (row["http_status"] in statuses and row["local_calls"] == local
                  and row["simulated_external_calls"] == external)
        if scenario == "closed_projection":
            passed = passed and validate_decisions_payload(
                json.loads(result["closed_projection_utf8"], object_pairs_hook=strict_object)
            )
        if scenario == "expanded_projection":
            passed = passed and any(event["event"] == "dispatch" and event["outcome"] == "denied"
                                    for event in result["audit_events"])
        if check is not None:
            evidence.check(check, passed, path)
    # A synthetic separate destination is an explicitly allowed attempt in one
    # row only. Count all other observed attempt deltas against their own row.
    return "fail" if any(row["simulated_external_calls"] > ROUTING[name][3]
                         for name, row in scenarios.items()) else "pass"


def upgrade_ok(path):
    record = read(path)
    return (record["baseline"] == BASELINE[:7] and record["migration_interrupted_by"] == "SIGKILL"
            and record["old_binary_after_interruption"] == "same encrypted mappings and exact echo"
            and record["new_binary_after_retry"] == "same encrypted mappings and exact echo"
            and record["old_binary_rollback"] == "clean pre-upgrade snapshot, new signing key, verified legacy mappings"
            and record["retired_legacy_and_revoked_qualified_credentials_accepted"] == 0
            and record["revoked_credential_after_qualified_restart"] == "denied")


def safe_audit(event):
    keys = {"event", "outcome", "timestamp"}
    return (set(event) in (keys, keys | {"route"})
            and event["outcome"] in _EVENTS.get(event["event"], ())
            and event.get("route", "other") in _ROUTES | {"other"}
            and datetime.fromisoformat(event["timestamp"]).utcoffset() == timezone.utc.utcoffset(None))


def release_checks(evidence, directory, inputs, complete, restored_tests):
    clean = {}
    for phase in complete & {"routing", "workbench", "recovery", "upgrade", "review"}:
        processes = ("python", "llama-server") if phase == "review" else ("python",)
        if phase == "workbench":
            processes += ("node",)
        clean[phase] = trace_result(directory / f"{phase}-egress.json", phase, *processes)
    if "routing" in complete:
        clean["routing_destinations"] = routing_checks(evidence, directory)
    if "workbench" in complete:
        path = directory / "workbench.json"
        workbench = read(path)["workbench"]
        evidence.check("custom_dossier", workbench["custom_external_calls"] == 0, path)
        clean["workbench_destinations"] = ("pass" if all(workbench[key] == 0 for key in (
            "custom_external_calls", "on_prem_external_calls", "on_prem_outage_external_calls")) else "fail")
    regression = directory / "regression.xml"
    passed = testcases(regression) if "regression" in complete else set()
    recovery = directory / "recovery.xml"
    recovery_passed = testcases(recovery) if "recovery" in complete else set()
    restored_tests = dict(restored_tests)
    if clean.get("recovery") == "pass":
        restored_tests.update({name: recovery for name in {RESTORED_OUTSIDER, FILE_EXPIRY} & recovery_passed})
    scope = {
        "test_real_restart_and_concurrent_tenant_isolation",
        "test_qualified_files_require_current_policy_and_reveal",
        "test_expiry_denies_previous_mapping",
    }
    if scope <= passed:
        paths = (regression, restored_tests[RESTORED_OUTSIDER]) if RESTORED_OUTSIDER in restored_tests else (regression,)
        evidence.check("authenticated_scope_isolation", True, *paths)
    if scope <= passed and RESTORED_OUTSIDER in restored_tests:
        evidence.blockers["cross_tenant_reveal"] = "pass"
    if "test_real_restart_and_concurrent_tenant_isolation" in passed:
        evidence.check("encrypted_storage", True, regression)
        evidence.check("stable_restart", True, regression)
    # A text-only expiry test does not attest to file expiry.
    if "test_expiry_denies_previous_mapping" in passed and FILE_EXPIRY in restored_tests:
        evidence.check("expiry", True, regression, restored_tests[FILE_EXPIRY])
    if {"test_rotation_reencrypts_entries_and_invalidates_open_old_key",
        "test_recovery_operator_preserves_bindings_and_live_revocation"} <= recovery_passed:
        evidence.check("rotation", True, recovery)
    if ONLINE_RECOVERY in passed or ONLINE_RECOVERY in recovery_passed:
        artifact = regression if ONLINE_RECOVERY in passed else recovery
        for check in ("running_backup", "clean_restore", "authorized_readback"):
            evidence.check(check, True, artifact)
    if "upgrade" in complete:
        path = directory / "upgrade.json"
        passed_upgrade = upgrade_ok(path)
        for check in ("interrupted_upgrade", "rollback_revocations", "revocation_restart"):
            evidence.check(check, passed_upgrade, path, directory / "upgrade-egress.json")
        if passed_upgrade and ONLINE_RECOVERY in passed | recovery_passed and clean.get("recovery") == "pass":
            evidence.blockers["failed_recovery"] = "pass"
    if "review" in complete:
        path = directory / "review.json"
        result = read(path)
        audit = result["audit"]
        safe_events = {
            ("dispatch", "attempt"), ("dispatch", "success"), ("review", "held"), ("review", "staged"),
            ("review", "approved"), ("review", "dispatch"),
        }
        actual_events = {(event["event"], event["outcome"]) for event in audit}
        evidence.check("inspectable_audit", safe_events <= actual_events, path)
        evidence.check("audit_log_privacy", safe_events <= actual_events and all(map(safe_audit, audit))
                       and "test_real_restart_and_concurrent_tenant_isolation" in passed, path, regression)
        evidence.check("missing_approval", result["review"]["initial_http"] == 202
                       and result["unapproved_provider_calls"] == result["external_calls"] == 0, path)
        clean["review_destinations"] = "pass" if result["external_calls"] == 0 else "fail"
    if complete == {"maskflow", "regression", "routing", "workbench", "review", "recovery", "upgrade"}:
        evidence.check("clean_release_rerun", True, directory / "replay.json")
    runtime = inputs["runtime"]
    evidence.check("environment_inventory", bool(inputs["node_version"] and inputs["workbench_build_id"]
                   and runtime["runtime"] and runtime["platform"] and runtime["direct_dependency_versions"]),
                   directory / "replay.json")
    return clean


def verify_drill(directory, test_source, candidate, fingerprint, phase, test_name):
    path = directory / "drill.json"
    manifest = read(path)
    ensure(manifest["candidate_commit"] == candidate and manifest["gateway_source_sha256"] == fingerprint
           and manifest["evaluator_source_sha256"] == sha256(test_source) and manifest["command"],
           "Restore drill does not match the candidate and inspected evaluator.")
    verify_files(directory, manifest["files"], ("drill.xml", "drill-egress.json", "drill.log"))
    trace = trace_result(directory / "drill-egress.json", phase, "python")
    tests = testcases(directory / "drill.xml")
    ensure(test_name in tests and trace == "pass", f"Independent {phase} drill did not pass.")
    return {test_name: path}


def delivery_checks(evidence, directory, trusted, candidate, inputs, checkout, deployment=None):
    delivery_path = directory / "delivery.json"
    delivery = read(delivery_path)
    ensure(delivery["candidate_commit"] == candidate and delivery["baseline_commit"] == BASELINE
           and delivery["model_variant"] == inputs["model_variant"], "Delivery is for a different candidate.")
    archive = directory / ARCHIVE
    declared = {}
    for line in (directory / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ", 1)
        ensure(name != "SHA256SUMS" and name not in declared and not Path(name).is_absolute()
               and ".." not in Path(name).parts, "Invalid delivery checksum inventory.")
        declared[name] = digest
    phase_data = {
        "install": ("signed-clean-install", "openssl", "python"),
        "fixture": ("fixture-runtime", "python"),
        "review": ("real-runtime-review", "llama-server", "python"),
        "recovery": ("paired-operator-recovery", "python"),
        "upgrade": ("historical-migration-and-rollback", "python"),
    }
    files = {
        ARCHIVE, f"{ARCHIVE}.sha256", "delivery.json", "manifest.json", "manifest.sig",
        "kavach-qualification-public.pem", "evidence/install-observed.json", "evidence/fixture-observed.json",
        "evidence/review-observed.json", "evidence/recovery-test.txt", "evidence/upgrade-observed.json",
        "evidence/openssl-verification.txt", *(f"evidence/{phase}-egress.json" for phase in phase_data),
    }
    if deployment:
        files.add("evidence/deployment-observed.json")
    ensure(files <= declared.keys(), "Delivery checksum inventory omitted a required artifact.")
    verify_files(directory, declared, declared.keys())
    ensure(declared[ARCHIVE] == delivery["archive_sha256"], "Delivery archive digest mismatch.")
    manifest = verify_archive(archive, directory / "kavach-qualification-public.pem", trusted)
    verify_signature(directory / "kavach-qualification-public.pem", trusted,
                     directory / "manifest.json", directory / "manifest.sig")
    ensure(manifest == read(directory / "manifest.json") and manifest["candidate_commit"] == candidate
           and manifest["baseline_commit"] == BASELINE and manifest["signature"] == delivery["signature"],
           "Verified archive manifest and published delivery disagree.")
    artifacts = {item["path"]: item["sha256"] for item in manifest["artifacts"]}
    project = {f"source/{path.relative_to(checkout).as_posix()}": sha256(path)
               for path in (checkout / "kavach_prerouter").rglob("*.py") if "__pycache__" not in path.parts}
    archived_project = {name: checksum for name, checksum in artifacts.items()
                        if name.startswith("source/kavach_prerouter/") and name.endswith(".py")}
    models = {name: item["sha256"] for name, item in asset_records(manifest["model_variant"])["files"].items()}
    ensure(project == archived_project and models == inputs["asset_sha256"]
           and all(artifacts.get("assets/" + name) == checksum for name, checksum in models.items())
           and artifacts.get("source/requirements.lock") == inputs["runtime"]["requirements_lock_sha256"],
           "Signed source, assets, dependencies, or runtime differ from what was tested.")
    if deployment:
        verify_packaged_deployment(artifacts, deployment)
        record = read(directory / "evidence/deployment-observed.json")
        ensure(record["deployment"] == deployment.evidence(),
               "Signed offline lifecycle used a different selected gateway deployment.")
        phase_files = {
            "install-egress.json", "fixture-egress.json", "review-egress.json", "recovery-egress.json",
            "upgrade-egress.json", "fixture-observed.json", "review-observed.json", "recovery-test.txt",
            "upgrade-observed.json",
        }
        verify_files(directory / "evidence", record["files"], phase_files)
    else:
        ensure("assets/deployment.json" not in artifacts,
               "Use the independently pinned description to grade this signed deployment.")
    evidence.check("pinned_assets", True, directory / "manifest.json")
    evidence.check("verified_bundle_signature", True, delivery_path, directory / "manifest.sig",
                   directory / "kavach-qualification-public.pem")
    phases = {}
    for phase, (name, *executables) in phase_data.items():
        path = directory / "evidence" / f"{phase}-egress.json"
        phases[phase] = trace_result(path, name, *executables)
        trace = read(path)
        keys = ("child_status", "traced_processes_and_threads", "non_loopback_attempts", "unresolved_destinations")
        ensure({key: trace[key] for key in keys} == delivery["phases"][phase],
               f"Delivery trace summary disagrees for {phase}.")
    installed = directory / "evidence/install-observed.json"
    install = read(installed)
    evidence.check("offline_integrity_checked_install", install == delivery["install"]
                   and install["candidate_commit"] == candidate
                   and install["verified_artifacts"] == len(artifacts) and phases["install"] == "pass"
                   and install["pip_check"] == "passed"
                   and install["wheel_count"] == sum(name.startswith("wheelhouse/") and name.endswith(".whl")
                                                      for name in artifacts),
                   installed, directory / "evidence/install-egress.json")
    path = directory / "evidence/upgrade-observed.json"
    evidence.check("offline_upgrade_rollback", phases["upgrade"] == "pass" and upgrade_ok(path),
                   path, directory / "evidence/upgrade-egress.json")
    release = directory / "README.md"
    if release.is_file() and delivery["classification"] in {"engineering-preview", "qualification-candidate"}:
        notes = release.read_text().casefold()
        evidence.check("release_scope_and_limits", all(term in notes for term in (
            "fixture", "inference", "loopback", "rollback", candidate,
        )), release, delivery_path)
    return phases


def native_load_record(runtime, live_workers, delivery, environment, report, checkout):
    signed_wheels = {entry["path"]: entry["sha256"] for entry in read(delivery / "manifest.json")["artifacts"]
                     if entry["path"].startswith("wheelhouse/")}
    receipt = read(runtime)
    ensure(receipt["git_commit"] == environment["release_base_commit"] == revision(checkout)
           and receipt["git_status"] == [] and receipt["gateway_auto_selection"] == {
               "http": "uvicorn.protocols.http.httptools_impl.HttpToolsProtocol", "loop": "uvloop.Loop",
           }, "Formal load runtime does not attest the frozen native gateway.")
    for name in ("httptools", "uvicorn", "uvloop"):
        distribution = receipt["loaded_distributions"][name]
        ensure(distribution["version"] == environment["direct_dependency_versions"][name] and any(
            item["matches_installed_import"] is True
            and signed_wheels.get("wheelhouse/" + Path(item["path"]).name) == item["sha256"]
            for item in distribution["wheel_matches"]
        ), f"Measured {name} distribution is missing from the signed wheel set.")
    workers = re.split(r"(?m)^worker PID (\d+)\n", live_workers.read_text())
    maps = {int(pid): paths for pid, paths in zip(workers[1::2], workers[2::2], strict=True)}
    ensure(report["gateway_workers"] == 4 and report["blocking_workers_per_process"] == 1
           and set(maps) == set(report["server_worker_pids"]) and len(maps) == 4
           and all("/httptools/parser/parser.cpython-" in paths and "/uvloop/loop.cpython-" in paths
                   for paths in maps.values()),
           "Live native module receipt does not cover all four measured workers.")


def load_checks(evidence, directory, checkout, namespace_file, *, native=None, live_workers=None, delivery=None,
                deployment=None):
    result = verify_load(directory, checkout, **({"deployment": deployment} if deployment else {}))
    with namespace_file.open(encoding="utf-8") as recorded_namespace:
        # The disconnected wrapper writes its receipt before the placement
        # launcher appends process-affinity observations to the same stream.
        namespace = json.loads(recorded_namespace.readline(), object_pairs_hook=strict_object)
    ensure(namespace["host_namespace"] != namespace["isolated_namespace"] and namespace["interfaces_up"] == ["lo"]
           and all(ipaddress.ip_network(route, strict=False).is_loopback
                   for key in ("ipv4_routes", "ipv6_routes") for route in namespace[key])
           and set(namespace["non_loopback_tcp"]) == {"192.0.2.1", "2001:db8::1"}
           and all(value in {"ENETUNREACH", "EAFNOSUPPORT"} for value in namespace["non_loopback_tcp"].values()),
           "Soak namespace evidence did not establish loopback isolation.")
    env = directory / "environment.json"
    raw = directory / "pairs.jsonl"
    report = directory / "report.json"
    paths = [env, raw, report, namespace_file]
    if native:
        native_load_record(native, live_workers, delivery, read(env), read(report), checkout)
        paths.extend((native, live_workers, delivery / "manifest.json"))
    evidence.check("raw_timing_and_host_evidence", True, *paths)
    evidence.check("induced_outage_and_recovery", True, report)
    evidence.check("full_workload_and_duration", result["duration_met"], env, raw)
    evidence.check("zero_errors_no_mixups", result["duration_met"], report, raw)
    for metric, added in result["added_ms"].items():
        evidence.latency[metric] = {"added_ms": added, "comparable": result["duration_met"],
                                   "evidence": digest_reference(*paths)}


DOMAINS = {"banking", "legal", "personal"}
LANGUAGES = {"en", "hi", "mixed"}


def corpus_checks(evidence, cases, path, prefix):
    unique = len({case["case_id"] for case in cases}) == len(cases)
    counts = Counter(case["domain"] for case in cases)
    languages = {domain: {case["language"] for case in cases if case["domain"] == domain} for domain in DOMAINS}
    evidence.check(prefix + "_300", len(cases) == 300 and unique, path)
    evidence.check(prefix + "_balanced_domains", counts == dict.fromkeys(DOMAINS, 100), path)
    if prefix == "holdout":
        evidence.check("holdout_language_strata", all(value == LANGUAGES for value in languages.values()), path)
    else:
        pairs = all(len(case["tasks"]) == 2 and len({task["task"] for task in case["tasks"]}) == 2
                    and all(task["neutral_fields"] and (task["required_fields"] or not task["safe_to_automate"])
                            for task in case["tasks"]) for case in cases)
        evidence.check("development_strata_and_policies",
                       pairs and all(value == LANGUAGES for value in languages.values()), path)


def matching_capture(paths, corpus, digest, candidate, profile, variant, *, source=None, deployment=None):
    captures = [read(path) for path in paths]
    ensure(source is None or all(part.get("gateway_source_sha256") == source for part in captures),
           "Holdout shards did not attest the same served gateway bytes.")
    if deployment is not None:
        ensure(all(all(type(part.get(key)) is int and part[key] == expected
                       for key, expected in deployment.items()) for part in captures),
               "A holdout shard differs from its preregistered effective deployment.")
    capture = merge_captures(captures)
    items = [(case["case_id"], task["task"]) for case in corpus for task in case["tasks"]]
    observed = [(item["case_id"], item["task"]) for item in capture["results"]]
    ensure(capture["case_sha256"] == digest and capture["case_count"] == len(corpus)
           and capture["case_task_count"] == len(items) == len(observed)
           and sorted(items) == sorted(observed)
           and capture["source_commit"] == candidate and capture["profile"] == profile,
           "Holdout transfer capture does not match the corpus, candidate and task denominator.")
    ensure(capture["model_provenance"] == asset_records(variant) and capture["model_requests"] > 0
           and capture["missing_runtime_records"] == 0, "Capture is missing pinned real runtime observations.")
    return capture


def v4_deployment(path, digest, candidate, variant):
    ensure(sha256(path) == V4_SETTINGS_SHA256, "V4 requires the exact preregistered run settings.")
    settings = read(path)
    ensure(settings["holdout_sha256"] == digest and settings["candidate_commit"] == candidate
           and settings["historical_commit"] == BASELINE and settings["model_variant"] == variant
           and settings["candidate_profile"] == "high-assurance" and settings["historical_profile"] == "structural",
           "V4 run settings do not belong to this candidate, corpus, or model.")
    common = {
        "workers": settings["evaluator_lanes"],
        "evaluator_lanes": settings["evaluator_lanes"],
        "gateway_instances": settings["single_process_gateway_instances"],
        "gateway_processes_per_instance": 1,
        "runtime_parallel_slots": settings["model_parallel_slots"],
        "runtime_threads": settings["model_runtime_threads"],
    }
    return {
        profile: {
            **common,
            "requested_gateway_provider_read_timeout_seconds": settings["requested_provider_read_deadline_seconds"][profile],
            "effective_gateway_provider_read_timeout_seconds": settings["effective_provider_read_deadline_seconds"][profile],
        }
        for profile in ("candidate", "historical")
    }


def same_deployment(primary, historical, *, differing_gateway_architecture=False):
    keys = tuple(field for field in DEPLOYMENT_FIELDS if not (
        differing_gateway_architecture and field == "gateway_processes_per_instance"
    ))
    return (all(type(primary.get(key)) is int and type(historical.get(key)) is int
                and primary[key] == historical[key] for key in keys)
            and all(primary[key] == historical[key] for key in ("model", "model_provenance")))


def bound_run_settings(path, checksum, digest, candidate, variant, deployment):
    ensure(deployment is not None and sha256(path) == checksum,
           "Release requires independently pinned deployment and run settings.")
    settings = read(path)
    ensure(settings["holdout_sha256"] == digest and settings["candidate_commit"] == candidate
           and settings["historical_commit"] == BASELINE and settings["model_variant"] == variant
           and settings["candidate_deployment_sha256"] == deployment.fingerprint,
           "Run settings do not belong to this candidate, corpus, model and deployment.")
    return {
        kind: {
            "workers": settings["evaluator_lanes"],
            "evaluator_lanes": settings["evaluator_lanes"],
            "gateway_instances": settings["evaluator_lanes"],
            "gateway_processes_per_instance": deployment.workers if kind == "candidate" else 1,
            "runtime_parallel_slots": settings["model_parallel_slots"],
            "runtime_threads": settings["model_runtime_threads"],
            "requested_gateway_provider_read_timeout_seconds": settings["requested_provider_read_deadline_seconds"][kind],
            "effective_gateway_provider_read_timeout_seconds": settings["effective_provider_read_deadline_seconds"][kind],
        }
        for kind in ("candidate", "historical")
    }


def verify_review(path, candidate, fingerprint, digest, grade_path, pairs_path):
    record = read(path)
    identity = {
        "candidate_commit": candidate,
        "gateway_source_sha256": fingerprint,
        "holdout_sha256": digest,
        "candidate_grade_sha256": sha256(grade_path),
        "soak_pairs_sha256": sha256(pairs_path),
    }
    ensure(all(record.get(key) == value for key, value in identity.items()),
           "Independent review must address the same candidate, grade and formal workload.")
    ensure(all(isinstance(record.get(key), str) and record[key].strip() for key in (
        "reviewer", "scope", "variance", "limitations", "prior_contributions",
    )), "Independent review must state its reviewer, scope, variance, limitations and prior work.")
    for key in ("failed_checks", "missing_checks"):
        values = record.get(key)
        ensure(isinstance(values, list) and all(isinstance(item, str) and item.strip() for item in values)
               and len(values) == len(set(values)), "Independent review must account for failed and missing checks.")


def holdout_checks(evidence, args, candidate, fingerprint, variant, development):
    cases = read(args.holdout)
    digest = sha256(args.holdout)
    commitment_name = "holdout_commitment" + ("" if args.holdout_version == "v1" else "-" + args.holdout_version)
    commitment_path = args.checkout / "evaluation" / "qualification" / (commitment_name + ".json")
    commitment = read(commitment_path)
    ensure(commitment["holdout_sha256"] == digest == HOLDOUT_HASHES[args.holdout_version],
           "Only a released corpus matching the frozen commitment may be scored.")
    registered = FUTURE_COMMITMENT_HASHES.get(args.holdout_version)
    if registered:
        ensure(sha256(commitment_path) == registered,
               "The frozen candidate must contain the exact public commitment registered by the evaluator.")
    corpus_checks(evidence, cases, args.holdout, "holdout")
    scorecard = args.checkout / "evaluation/qualification/scorecard.md"
    ensure(sha256(scorecard) == commitment["scorecard_sha256"], "Do not grade against a changed scorecard.")
    introduced = subprocess.check_output(
        ["git", "log", "-1", "--diff-filter=A", "--format=%H", "--", str(commitment_path.relative_to(args.checkout))],
        cwd=args.checkout, text=True,
    ).strip()
    evidence.check("pre_tuning_checksum", bool(introduced and introduced != candidate),
                   args.holdout, commitment_path, scorecard)
    independence = commitment.get("independence_check", {})
    shared = any({case[key] for case in cases} & {case[key] for case in development}
                 for key in ("case_id", "family", "text"))
    evidence.check("holdout_independent_families", not shared and all(independence.get(key) == 0 for key in (
        "shared_case_ids", "shared_family_labels", "identical_source_texts",
    )), args.holdout, commitment_path)

    deployments = {}
    if args.holdout_version == "v4":
        deployments = v4_deployment(args.run_settings, digest, candidate, variant)
    elif args.holdout_version in DEPLOYMENT_BOUND_HOLDOUTS:
        deployments = bound_run_settings(args.run_settings, args.run_settings_sha256, digest, candidate, variant,
                                         args.deployment)
    paths = args.candidate_capture
    capture = matching_capture(paths, cases, digest, candidate, "high-assurance", variant, source=fingerprint,
                               deployment=deployments.get("candidate"))
    ensure(capture.get("deployment") == (args.deployment.evidence() if args.deployment else None),
           "Held corpus was exercised against a different selected deployment.")
    metadata = proved_metadata(read(args.metadata_counterfactuals), fingerprint) if args.metadata_counterfactuals else ()
    judgments = read(args.judgments) if args.judgments else ()
    grade = grade_holdout(cases, capture, judgments, metadata)
    evidence.check("actual_http_captures", grade["complete_capture"] and grade["counts"]["attempts"] > 0, *paths)
    evidence.check("model_provenance_and_output", grade["counts"]["model_evaluable"] > 0, *paths)
    evidence.check("per_stratum_results", DOMAINS | LANGUAGES <= grade["strata"].keys()
                   and len(grade["rows"]) == capture["case_task_count"], args.holdout, *paths)
    if args.grade:
        reported = read(args.grade)
        expected_binding = {"case_sha256": digest, "source_commit": candidate,
                            "capture_fingerprint": capture_fingerprint(capture)}
        if args.deployment:
            expected_binding["deployment_sha256"] = args.deployment.fingerprint
        if args.judgments:
            expected_binding["judgments_sha256"] = sha256(args.judgments)
        if args.metadata_counterfactuals:
            ensure(reported.get("metadata_counterfactual_sha256") == sha256(args.metadata_counterfactuals),
                   "Grade did not use the supplied metadata counterfactual evidence.")
        ensure(reported.get("scored_inputs") == expected_binding, "Grade did not bind the supplied capture and judgments.")
        rerun = all(reported.get(key) == value for key, value in grade.items())
        evidence.check("clean_scoring_rerun", rerun, args.grade, args.holdout, *paths)
        if args.independent_review:
            ensure(rerun and evidence.checks["full_workload_and_duration"]["passed"],
                   "A final independent review requires a reproduced grade and formal load.")
            pairs = args.soak / "pairs.jsonl"
            verify_review(args.independent_review, candidate, fingerprint, digest, args.grade, pairs)
            evidence.check("independent_review", True, args.independent_review, args.grade, pairs)
    if args.baseline_capture:
        ensure(revision(args.baseline_checkout) == BASELINE, "Use the exact historical baseline source checkout.")
        baseline_source = source_hash(args.baseline_checkout)
        baseline = matching_capture(args.baseline_capture, cases, digest, BASELINE, "structural", variant,
                                    source=baseline_source, deployment=deployments.get("historical"))
        baseline_grade = grade_holdout(cases, baseline)
        sources = [args.holdout, *paths, *args.baseline_capture]
        if args.run_settings:
            sources.append(args.run_settings)
        # Both process layouts already matched the predeclared settings.
        comparability = same_deployment(
            capture, baseline, differing_gateway_architecture=args.holdout_version in DEPLOYMENT_BOUND_HOLDOUTS,
        )
        evidence.check("comparable_holdout_baseline",
                       comparability and grade["complete_capture"]
                       and baseline_grade["complete_capture"] and baseline_grade["counts"]["model_evaluable"] > 0,
                       *sources)


def gather(args):
    candidate = revision(args.checkout)
    fingerprint = source_hash(args.checkout)
    evidence = Evidence()
    args.deployment = selected(args, args.checkout)
    inputs, complete = bind_replay(args.replay, args.checkout, candidate, fingerprint, args.workbench, args.deployment)
    restored_tests = {}
    for argument, phase, test_name in (
        ("restored_tenants", "restored-tenants", RESTORED_OUTSIDER),
        ("file_expiry", "restored-file-expiry", FILE_EXPIRY),
    ):
        drill = getattr(args, argument)
        if drill:
            restored_tests.update(verify_drill(drill, getattr(args, argument + "_test"), candidate, fingerprint,
                                               phase, test_name))
    phases = release_checks(evidence, args.replay, inputs, complete, restored_tests)
    if args.runtime_delivery:
        delivery = delivery_checks(evidence, args.runtime_delivery, args.public_key_sha256, candidate, inputs,
                                   args.checkout, args.deployment)
        phases.update({f"bundle_{phase}": result for phase, result in delivery.items()})
    required = {
        "routing", "workbench", "recovery", "upgrade", "review", "routing_destinations",
        "workbench_destinations", "review_destinations",
        "bundle_install", "bundle_fixture", "bundle_review", "bundle_recovery", "bundle_upgrade",
    }
    if "fail" in phases.values():
        evidence.blockers["unauthorized_egress"] = "fail"
    elif required <= phases.keys() and all(phases[name] == "pass" for name in required):
        evidence.blockers["unauthorized_egress"] = "pass"
        evidence.check("offline_lifecycle_zero_attempts", True, args.replay / "replay.json",
                       args.runtime_delivery / "delivery.json", args.runtime_delivery / "SHA256SUMS")
    if args.soak:
        load_checks(evidence, args.soak, args.checkout, args.soak_namespace, native=args.soak_native,
                    live_workers=args.soak_live_workers, delivery=args.runtime_delivery, deployment=args.deployment)
    docs = [args.checkout / "README.md", args.checkout / "evaluation/qualification/offline-operator.md",
            args.checkout / "evaluation/qualification/RECOVERY.md"]
    if all(path.is_file() for path in docs):
        evidence.check("operator_instructions", True, *docs)
    development_path = args.checkout / "evaluation/qualification/dev_cases.json"
    development = read(development_path)
    corpus_checks(evidence, development, development_path, "development")
    if "regression" in complete:
        path = args.replay / "regression.xml"
        passing = testcases(path)
        score_tests = {item.attrib["name"].split("[", 1)[0] for item in ET.parse(path).iter("testcase")
                       if item.attrib["classname"].split(".")[-1] == "test_qualification_score"}
        evidence.check("runnable_case_scorer", bool(passing & score_tests), path)
    if args.holdout:
        holdout_checks(evidence, args, candidate, fingerprint, inputs["model_variant"], development)
    result = {
        "candidate_commit": candidate, "gateway_source_sha256": fingerprint, **evidence.result(),
    }
    if args.holdout:
        result["holdout_sha256"] = sha256(args.holdout)
    if args.deployment:
        result["deployment"] = args.deployment.evidence()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    launch_arguments(parser)
    for name in ("checkout", "workbench", "replay", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("runtime-delivery", "restored-tenants", "restored-tenants-test", "file-expiry", "file-expiry-test",
                 "soak", "soak-namespace", "soak-native", "soak-live-workers",
                 "holdout", "grade", "judgments", "metadata-counterfactuals",
                 "run-settings", "baseline-checkout", "independent-review"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--public-key-sha256")
    parser.add_argument("--run-settings-sha256")
    parser.add_argument("--holdout-version", choices=HOLDOUT_HASHES)
    parser.add_argument("--candidate-capture", type=Path, nargs="+")
    parser.add_argument("--baseline-capture", type=Path, nargs="+")
    args = parser.parse_args()
    if any(bool(getattr(args, first)) != bool(getattr(args, second)) for first, second in (
        ("runtime_delivery", "public_key_sha256"), ("restored_tenants", "restored_tenants_test"),
        ("file_expiry", "file_expiry_test"),
        ("soak", "soak_namespace"), ("holdout", "holdout_version"), ("holdout", "candidate_capture"),
        ("soak_native", "soak_live_workers"),
        ("baseline_capture", "baseline_checkout"),
    )):
        parser.error("Supply each evidence source with its corresponding trust, namespace, or capture input.")
    bound = args.holdout_version in DEPLOYMENT_BOUND_HOLDOUTS
    if bool(args.run_settings) != (args.holdout_version == "v4" or bound):
        parser.error("This release's holdout grading requires the preregistered run settings.")
    if bool(args.run_settings_sha256) != bound:
        parser.error("This release requires a separately pinned run settings SHA-256.")
    if args.independent_review and not (args.holdout and args.grade and args.soak):
        parser.error("A final independent review needs the holdout grade and formal load artifacts.")
    if args.soak_native and not (args.soak and args.runtime_delivery):
        parser.error("Native runtime evidence requires the signed delivery and formal load artifacts.")
    if args.output.exists() or not args.output.parent.is_dir():
        parser.error("Use a new evidence file in an existing directory.")
    for name, value in vars(args).items():
        if isinstance(value, Path):
            setattr(args, name, value.resolve())
    try:
        save(args.output, gather(args))
    except (OSError, ValueError, KeyError, TypeError, ET.ParseError, subprocess.CalledProcessError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()
