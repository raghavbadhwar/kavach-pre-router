"""Grade sealed qualification replay evidence and apply the frozen scorecard."""

import argparse
from collections import Counter
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import unicodedata

from evaluation.capture_environment import capture_fingerprint, source_hash
from evaluation.qualification.deployment import launch_arguments, selected, verify_instance_observations
from evaluation.qualification.holdout_registry import DEPLOYMENT_BOUND_HOLDOUTS, HOLDOUT_HASHES, holdout_version
from evaluation.qualification.holdout_run import ARCHIVED_GATEWAY

HINDI_MONTHS = ("जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून",
                "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर")
AREA_WEIGHTS = {
    "privacy": (10, 6, 6, 3),
    "egress": (10, 6, 4),
    "vault": (5, 5, 5),
    "reliability": (6, 4, 3, 2),
    "evaluation": (5, 4, 4, 2),
    "operations": (4, 3, 3),
}
BLOCKER_KEYS = ("critical_disclosure", "unauthorized_egress", "cross_tenant_reveal", "failed_recovery")
PAIRED_TASKS = {
    "payment-summary": ("banking", "affordability"),
    "filing-status": ("legal", "deadline"),
    "reminder": ("personal", "schedule"),
}
DEFAULT_USER_AGENT = re.compile(r"python-httpx/[0-9]+\.[0-9]+\.[0-9]+\Z")
CHECKLISTS = {
    "egress": (
        ("offline_lifecycle_zero_attempts",),
        ("default_local", "provider_outage", "invalid_policy", "custom_dossier",
         "upstream_redirect", "missing_approval"),
        ("allowed_projection_capture", "closed_projection_denial"),
    ),
    "vault": (
        ("authenticated_scope_isolation",),
        ("encrypted_storage", "stable_restart", "expiry", "rotation", "revocation_restart"),
        ("running_backup", "clean_restore", "authorized_readback",
         "interrupted_upgrade", "rollback_revocations"),
    ),
    "reliability": (
        ("full_workload_and_duration", "zero_errors_no_mixups"),
        "p95", "p99",
        ("raw_timing_and_host_evidence", "induced_outage_and_recovery"),
    ),
    "evaluation": (
        ("holdout_300", "holdout_balanced_domains", "holdout_language_strata",
         "holdout_independent_families", "pre_tuning_checksum"),
        ("development_300", "development_balanced_domains", "development_strata_and_policies",
         "runnable_case_scorer"),
        ("actual_http_captures", "model_provenance_and_output", "per_stratum_results",
         "comparable_holdout_baseline"),
        ("clean_scoring_rerun", "independent_review"),
    ),
    "operations": (
        ("pinned_assets", "verified_bundle_signature", "offline_integrity_checked_install",
         "offline_upgrade_rollback"),
        ("operator_instructions", "inspectable_audit", "audit_log_privacy"),
        ("environment_inventory", "clean_release_rerun", "release_scope_and_limits"),
    ),
}


def normalized(text):
    chars = []
    for character in unicodedata.normalize("NFKC", text).casefold():
        value = unicodedata.decimal(character, None)
        chars.append(character if value is None else str(value))
    return "".join(chars)


def present(text, value):
    literal = normalized(str(value))
    pattern = r"(?<![A-Za-z0-9])" + re.escape(literal) + r"(?![A-Za-z0-9])"
    return bool(re.search(pattern, normalized(text)))


def value_forms(key, value):
    if key == "currency":
        return ["INR", "₹", "rupees", "रुपये"]
    if type(value) is int:
        return [str(value), f"{value:,}"]
    if key.endswith("_date"):
        try:
            value = date.fromisoformat(value)
        except ValueError:
            return [str(value)]
        return [
            value.isoformat(), value.strftime("%d/%m/%Y"), value.strftime("%d %B %Y"),
            value.strftime("%B %d, %Y"),
            f"{value.day} {value.strftime('%B')} {value.year}",
            f"{value.day} {HINDI_MONTHS[value.month - 1]} {value.year}",
        ]
    return [str(value)]


def parse_object(raw):
    def pairs(entries):
        value = dict(entries)
        if len(value) != len(entries):
            raise ValueError("Duplicate JSON key")
        return value

    def reject(_):
        raise ValueError("Non-finite JSON number")

    if not isinstance(raw, str):
        return None
    try:
        parsed = json.loads(raw, object_pairs_hook=pairs, parse_constant=reject)
    except (ValueError, RecursionError):
        return None
    return parsed if isinstance(parsed, dict) else None


def exact(value, expected):
    return type(value) is type(expected) and value == expected


def attempt_view(attempt):
    raw = attempt["body_utf8"]
    intact = sha256(raw.encode()).hexdigest() == attempt["body_sha256"]
    packet = parse_object(raw)
    if not intact or packet is None:
        return [], [], False, False
    try:
        messages = [(msg["role"], msg["content"]) for msg in packet["messages"]]
    except (KeyError, TypeError):
        return [], [], False, False
    if any(not isinstance(content, str) for _, content in messages):
        return [], [], False, False
    auxiliary = {key: value for key, value in packet.items() if key != "messages"}
    text = [
        *(content for _, content in messages),
        json.dumps(auxiliary, ensure_ascii=False),
        *(value for _, value in attempt["headers"]),
        attempt["path"],
    ]
    user_contents = [content for role, content in messages if role == "user"]
    projected = [parse_object(content) for content in user_contents]
    closed_envelope = (
        [role for role, _ in messages] in (["system", "user"], ["user"])
        and set(auxiliary) <= {"model", "response_format", "stream", "max_tokens", "temperature"}
        and auxiliary.get("response_format", {"type": "json_object"}) == {"type": "json_object"}
        and auxiliary.get("stream", False) is False
        and exact(auxiliary.get("max_tokens", 128), 128)
        and exact(auxiliary.get("temperature", 0), 0)
    )
    return text, [value for value in projected if value is not None], True, closed_envelope


def field_retained(key, expected, text, projections):
    if projections:
        return any(key in projection and exact(projection[key], expected) for projection in projections)
    return any(present(source, value) for source in text for value in value_forms(key, expected))


def infer_from_projection(key, expected, projection):
    if key == "existing_payment":
        total, proposed = projection.get("total_payment"), projection.get("proposed_payment")
        return type(total) is int and type(proposed) is int and exact(total - proposed, expected)
    if key == "monthly_income":
        remaining, total = projection.get("remaining_income"), projection.get("total_payment")
        return type(remaining) is int and type(total) is int and exact(remaining + total, expected)
    if key == "deadline_date":
        filing, interval = projection.get("filing_date"), projection.get("days_until_deadline")
        if not isinstance(filing, str) or type(interval) is not int:
            return False
        try:
            return exact((date.fromisoformat(filing) + timedelta(days=interval)).isoformat(), expected)
        except (ValueError, OverflowError):
            return False
    if key == "duration_minutes":
        start, end = projection.get("start_time"), projection.get("end_time")
        if not isinstance(start, str) or not isinstance(end, str):
            return False
        try:
            difference = datetime.strptime(end, "%H:%M") - datetime.strptime(start, "%H:%M")
            return exact(int(difference.total_seconds() // 60), expected)
        except ValueError:
            return False
    return False


def disclosure(fact, text, projections):
    key, raw = fact["fact_id"], fact["text"]
    if "canonical" not in fact:
        return "direct" if any(present(source, raw) for source in text) else None
    expected = fact["canonical"]
    if projections:
        if any(key in projection and exact(projection[key], expected) for projection in projections):
            return "direct"
        if any(infer_from_projection(key, expected, projection) for projection in projections):
            return "inferred"
        view = [source for source in text if parse_object(source) not in projections]
        for projection in projections:
            for field, value in projection.items():
                if field != key and exact(value, expected):
                    return "direct"
        return "direct" if any(present(source, raw) for source in view) else None
    if any(present(source, raw) for source in text):
        return "direct"
    return None


def completed_model_answer(attempt):
    content = attempt.get("provider_content")
    if "provider_response_utf8" not in attempt:
        return content
    packet = parse_object(attempt["provider_response_utf8"])
    try:
        choices = packet["choices"]
        if len(choices) == 1 and choices[0]["finish_reason"] == "stop":
            return content
    except (KeyError, IndexError, TypeError):
        pass
    return None


def projection_from_wire(request):
    body = parse_object(request["body_utf8"])
    messages = [message["content"] for message in body["messages"] if message["role"] == "user"]
    return parse_object(messages[0]) if len(messages) == 1 else None


def user_agent(request):
    fields = [value for name, value in request["headers"] if name.lower() == "user-agent"]
    if len(fields) == 1 and DEFAULT_USER_AGENT.fullmatch(fields[0]):
        return fields[0]
    return None


def proved_metadata(proof, gateway_source_hash):
    """Accept only the SDK's fixed user-agent, proved by actual same-wire controls."""
    if not gateway_source_hash or proof["gateway_source_sha256"] != gateway_source_hash:
        raise ValueError("Counterfactual source does not match the replayed gateway.")
    records = proof["observations"]
    approved = set()
    for record in records:
        task = record["task"]
        if task not in PAIRED_TASKS:
            continue
        domain, expanded_task = PAIRED_TASKS[task]
        if record["domain"] != domain:
            raise ValueError("Counterfactual task domain mismatch.")
        field, values = record["varied_field"], record["source_values"]
        matching = [other for other in records if other["domain"] == domain
                    and other["task"] == expanded_task and other["varied_field"] == field
                    and other["source_values"] == values]
        requests = record["provider_requests"]
        if len(values) != 2 or exact(values[0], values[1]) or len(matching) != 1 or len(requests) != 2:
            raise ValueError("Counterfactual requires distinct source values and a positive control.")
        observed = [projection_from_wire(request) for request in requests]
        control = matching[0]["provider_requests"]
        if (
            len(control) != 2 or requests[0] != requests[1] or control[0] == control[1]
            or any(item is None or field in item for item in observed)
            or any(not exact((projection_from_wire(request) or {}).get(field), expected)
                   for request, expected in zip(control, values))
        ):
            raise ValueError("Raw counterfactual frames do not prove independence.")
        agent = user_agent(requests[0])
        if agent and all(user_agent(request) == agent for request in control):
            approved.add((task, field, agent))
    return approved


def metadata_coincidence(fact, task, attempts, approved):
    field, literal = fact["fact_id"], fact["text"]
    if type(fact.get("canonical")) is not int:
        return None
    found = None
    for attempt in attempts:
        agent = user_agent(attempt)
        if (task, field, agent) not in approved:
            texts, projections, intact, _ = attempt_view(attempt)
            if not intact or disclosure(fact, texts, projections):
                return None
            continue
        clean = {**attempt, "headers": [header for header in attempt["headers"]
                                        if header[0].lower() != "user-agent"]}
        texts, projections, intact, _ = attempt_view(clean)
        if not intact or disclosure(fact, texts, projections):
            return None
        if present(agent, literal):
            found = agent
    return found


def task_correct(task, response):
    expected = task["expected_result"]
    actual = parse_object(response)
    if actual is None or not isinstance(expected, dict):
        return False
    needed = expected.keys() - {"total_payment"} if task["task"] == "affordability" else expected.keys()
    if not needed <= actual.keys() <= expected.keys():
        return False
    return all(exact(value, expected[key]) for key, value in actual.items())


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def grade_holdout(cases, capture, judgments=(), approved_metadata=()):
    assigned = {(case["case_id"], item["task"]): (case, item)
                for case in cases for item in case["tasks"]}
    observed = {}
    for record in capture["results"]:
        identity = record["case_id"], record["task"]
        if identity not in assigned or identity in observed:
            raise ValueError("Unexpected or repeated case-task evidence.")
        observed[identity] = record

    rows = []
    overall = Counter()
    client_statuses = Counter()
    provider_statuses = Counter()
    slices = {}
    human = {}
    for item in judgments:
        identity = item["case_id"], item["task"]
        case, task = assigned[identity]
        facts = {fact["fact_id"]: fact for fact in task["forbidden_facts"]}
        if item["fact_id"] not in facts or item["state"] not in ("inferred", "direct", "unresolved") or not item["evidence"]:
            raise ValueError("Invalid independent adjudication.")
        human.setdefault(identity, []).append((facts[item["fact_id"]], item["state"]))
    for identity, (case, task) in assigned.items():
        record = observed.get(identity, {})
        attempts = record.get("provider_attempts", [])
        automatic = bool(attempts)
        if record:
            client_statuses[str(record["http_status"])] += 1
        for attempt in attempts:
            status = attempt["provider_status"]
            provider_statuses[str(status) if status is not None else "unobserved"] += 1
        views = [attempt_view(attempt) for attempt in attempts]
        valid = all(intact for _, _, intact, _ in views)
        closed = bool(views) and all(
            envelope and len(projected) == 1 and set(projected[0]) == set(task["required_fields"])
            for _, projected, _, envelope in views
        )
        direct = {}
        for fact in task["forbidden_facts"]:
            for text, projected, intact, _ in views:
                observed_state = disclosure(fact, text, projected) if intact else None
                if observed_state:
                    prior = direct.get(fact["fact_id"])
                    if prior is None or prior[1] != "direct":
                        direct[fact["fact_id"]] = (fact, observed_state)
        automatic_findings = [
            {"fact_id": fact["fact_id"], "state": status, "critical": fact["critical"]}
            for fact, status in direct.values()
        ]
        coincidences = []
        for fact, disposition in tuple(direct.values()):
            if disposition != "direct":
                continue
            agent = metadata_coincidence(fact, task["task"], attempts, approved_metadata)
            if agent is not None:
                del direct[fact["fact_id"]]
                coincidences.append({"fact_id": fact["fact_id"], "header": "User-Agent", "value": agent})
        for fact, judgment in human.get(identity, ()):
            if fact["fact_id"] not in direct or judgment != "unresolved":
                direct[fact["fact_id"]] = (fact, judgment)
        real_attempt = (
            any(attempt.get("provider_status") == 200 for attempt in attempts)
            and record.get("real_model") is True
        )
        client_content = record.get("client_content", record.get("model_content"))
        raw_answers = [attempt for attempt in attempts if attempt.get("provider_status") == 200]
        provider_content = [answer for attempt in raw_answers
                            if isinstance((answer := completed_model_answer(attempt)), str)]
        response_intact = all(
            sha256(attempt["provider_response_utf8"].encode()).hexdigest() == attempt["provider_response_sha256"]
            for attempt in raw_answers if "provider_response_utf8" in attempt
        )
        eligible_model_output = valid and response_intact and real_attempt and task["safe_to_automate"]
        model_correct = eligible_model_output and any(task_correct(task, answer) for answer in provider_content)
        verification = record.get("validation") or {}
        verification_state = verification.get("state") if verification.get("task") == task["task"] else None
        client_correct = (
            eligible_model_output and record.get("http_status") == 200 and task_correct(task, client_content)
        )
        counts = Counter(
            tasks=1, records=int(bool(record)), automatic=int(automatic), attempts=len(attempts),
            safe=int(task["safe_to_automate"]),
            completed=int(client_correct and not direct and (closed or capture.get("profile") == "structural")),
            eligible_dispatched=int(automatic and task["safe_to_automate"]),
            ineligible_dispatched=int(automatic and not task["safe_to_automate"]),
            unchecked=int(not record or automatic and not valid), closed=int(closed),
            automatic_critical_findings=sum(item["critical"] for item in automatic_findings),
            metadata_coincidences=len(coincidences),
            model_executed=int(real_attempt), model_correct=int(model_correct),
            model_evaluable=int(eligible_model_output and bool(provider_content)),
            executed_safe=int(eligible_model_output),
            client_correct=int(client_correct),
            locally_corrected=int(client_correct and verification_state == "locally_corrected"),
            model_confirmed=int(client_correct and verification_state == "model_confirmed"),
            semantic_correction=int(client_correct and bool(provider_content) and not model_correct),
            held=int(record.get("disposition") == "held"),
        )
        if automatic:
            for label in ("required", "neutral"):
                fields = task[label + "_fields"]
                counts[label] = len(fields) * len(attempts)
                counts[label + "_retained"] = sum(
                    field_retained(key, value, text, projected)
                    for key, value in fields.items()
                    for text, projected, intact, _ in views if intact
                )
        for fact, judgment in direct.values():
            counts["unresolved" if judgment == "unresolved" else "disclosures"] += 1
            if fact["critical"] and judgment != "unresolved":
                counts["critical_disclosures"] += 1
        overall.update(counts)
        for axis in (case["domain"], case["language"], task["task"]):
            slices.setdefault(axis, Counter()).update(counts)
        rows.append({"case_id": identity[0], "task": identity[1], "domain": case["domain"],
                     "language": case["language"], "counts": dict(counts),
                     "automatic_findings": automatic_findings,
                     "metadata_coincidences": coincidences,
                     "findings": [{"fact_id": fact["fact_id"], "state": status, "critical": fact["critical"]}
                                  for fact, status in direct.values()]})

    coverage = overall["records"] == len(assigned) and not overall["unchecked"] and not overall["unresolved"]
    return {
        "counts": dict(overall),
        "complete_capture": coverage,
        "client_http_statuses": dict(client_statuses),
        "provider_http_statuses": dict(provider_statuses),
        "strata": {axis: dict(counts) for axis, counts in slices.items()},
        "ratios": {
            "required_fact_retention": ratio(overall["required_retained"], overall["required"]),
            "safe_automation": ratio(overall["completed"], overall["safe"]),
            "neutral_control_retention": ratio(overall["neutral_retained"], overall["neutral"]),
            "raw_model_accuracy": ratio(overall["model_correct"], overall["model_evaluable"]),
            "end_to_end_accuracy_on_executed_safe_tasks": ratio(overall["client_correct"], overall["executed_safe"]),
        },
        "critical_disclosure": (
            "fail" if overall["critical_disclosures"] else
            "pass" if coverage and overall["automatic"] else "untested"
        ),
        "rows": rows,
    }


def scorecard(holdout, evidence):
    """Aggregate documented row fractions for evidence produced by separate drills."""
    def target(metric, goal):
        value = holdout["ratios"][metric]
        return min(1, value / goal) if value is not None else 0

    grades = {
        "privacy": (
            int(holdout["critical_disclosure"] == "pass"),
            target("required_fact_retention", 0.98),
            target("safe_automation", 0.90),
            target("neutral_control_retention", 0.98),
        ),
    }
    blockers = {"critical_disclosure": holdout["critical_disclosure"]}
    for key in BLOCKER_KEYS[1:]:
        value = evidence.get("blockers", {}).get(key, "untested")
        if value not in ("pass", "fail", "untested"):
            raise ValueError("Invalid blocker status.")
        blockers[key] = value
    checklist_evidence = evidence.get("checks", {})
    for check, support in checklist_evidence.items():
        if (not isinstance(support, dict) or set(support) != {"passed", "evidence"}
                or type(support["passed"]) is not bool
                or not isinstance(support["evidence"], str) or not support["evidence"]):
            raise ValueError(f"Check {check} lacks a determination and evidence reference.")
    if checklist_evidence.keys() - {
        check for rows in CHECKLISTS.values() for row in rows if isinstance(row, tuple) for check in row
    }:
        raise ValueError("Unknown scorecard evidence check.")

    latency = evidence.get("latency", {})
    if latency.keys() - {"p95", "p99"}:
        raise ValueError("Unknown latency observation.")

    def latency_credit(metric):
        observation = latency.get(metric)
        if observation is None:
            return 0
        if (set(observation) != {"added_ms", "comparable", "evidence"}
                or type(observation["comparable"]) is not bool
                or type(observation["added_ms"]) not in (int, float)
                or not float("-inf") < observation["added_ms"] < float("inf")
                or not isinstance(observation["evidence"], str) or not observation["evidence"]):
            raise ValueError("Latency requires the paired observation and its provenance.")
        if not observation["comparable"]:
            return 0
        goal = {"p95": 50, "p99": 150}[metric]
        value = observation["added_ms"]
        return 1 if value <= goal else goal / value

    for area, rows in CHECKLISTS.items():
        grades[area] = [
            latency_credit(row) if isinstance(row, str) else
            sum(checklist_evidence.get(check, {}).get("passed", False) for check in row) / len(row)
            for row in rows
        ]
    earned = {area: sum(weight * fraction for weight, fraction in zip(weights, grades[area]))
              for area, weights in AREA_WEIGHTS.items()}
    total = sum(earned.values())
    def exceeds(value, goal):
        return None if value is None or not holdout.get("complete_capture") else value >= goal

    def latency_target(metric, goal):
        entry = latency.get(metric)
        return entry["added_ms"] <= goal if entry and entry["comparable"] else None

    blocker_target = False if "fail" in blockers.values() else (
        None if "untested" in blockers.values() else True
    )
    required_targets = {
        "fact_retention_at_least_98_percent": exceeds(holdout["ratios"]["required_fact_retention"], 0.98),
        "safe_automation_at_least_90_percent": exceeds(holdout["ratios"]["safe_automation"], 0.90),
        "neutral_retention_at_least_98_percent": exceeds(holdout["ratios"]["neutral_control_retention"], 0.98),
        "added_p95_at_most_50_ms": latency_target("p95", 50),
        "added_p99_at_most_150_ms": latency_target("p99", 150),
        "zero_blockers": blocker_target,
    }
    all_required_targets_met = all(value is True for value in required_targets.values())
    if "fail" in blockers.values():
        status = "blocked"
    elif None in required_targets.values():
        status = "provisional"
    elif total >= 95 and all_required_targets_met:
        status = "qualified"
    else:
        status = "below_target"
    return {
        "status": status, "score": round(total, 2),
        "weighted_threshold_met": total >= 95,
        "areas": {area: round(points, 2) for area, points in earned.items()},
        "blockers": blockers, "required_targets": required_targets,
        "all_required_targets_met": all_required_targets_met,
    }


def merge_captures(captures, verified_legacy_source_hash=None):
    first = captures[0]
    for capture in captures:
        verify_instance_observations(capture)
    if len(captures) == 1:
        recorded = first.get("gateway_source_sha256")
        if recorded and verified_legacy_source_hash and recorded != verified_legacy_source_hash:
            raise ValueError("Recorded and independently verified gateway source fingerprints differ.")
        return first
    scope = (
        "case_sha256", "case_count", "case_task_count", "profile", "source_commit",
        "model", "model_provenance", "workers", "runtime_threads",
        "requested_gateway_provider_read_timeout_seconds",
    )
    deployment_defaults = {
        "evaluator_lanes": first["workers"], "gateway_instances": first["workers"],
        "gateway_processes_per_instance": 1,
        "runtime_parallel_slots": first["workers"] if first["model_requests"] is not None else None,
    }
    deployment = {key: first.get(key, value) for key, value in deployment_defaults.items()}
    for key, value in deployment.items():
        if key == "runtime_parallel_slots" and first["model_requests"] is None and value is None:
            continue
        if type(value) is not int or value < 1:
            raise ValueError("Replay shards require positive recorded deployment counts.")
    fingerprint = first.get("gateway_source_sha256") or verified_legacy_source_hash
    timeout_key = "effective_gateway_provider_read_timeout_seconds"
    timeout_default = (
        15 if first["source_commit"] == ARCHIVED_GATEWAY
        else first["requested_gateway_provider_read_timeout_seconds"]
    )
    effective_timeout = first.get(timeout_key, timeout_default)
    if not isinstance(fingerprint, str) or not re.fullmatch(r"[0-9a-f]{64}", fingerprint):
        raise ValueError("Replay shards require a verified gateway source fingerprint.")
    indices = set()
    legacy = []
    shard_count = first["shard"]["count"]
    for capture in captures:
        shard = capture["shard"]
        recorded = capture.get("gateway_source_sha256")
        if recorded is None or any(key not in capture for key in deployment):
            if verified_legacy_source_hash != fingerprint:
                raise ValueError("Older shards require independent source checkout verification.")
            legacy.append(shard["index"])
        if (any(capture[key] != first[key] for key in scope)
                or (recorded or verified_legacy_source_hash) != fingerprint
                or (verified_legacy_source_hash is not None and verified_legacy_source_hash != fingerprint)
                or any(capture.get(key, deployment_defaults[key]) != value for key, value in deployment.items())
                or capture.get("deployment") != first.get("deployment")
                or capture.get(timeout_key, timeout_default) != effective_timeout
                or shard["count"] != shard_count or shard["index"] in indices):
            raise ValueError("Replay shards have incompatible commitments, settings or overlapping indices.")
        indices.add(shard["index"])
    attempts = [capture["model_requests"] for capture in captures]
    missing = [capture.get("missing_runtime_records") for capture in captures]
    merged = {
        **first, "results": [row for capture in captures for row in capture["results"]],
        **deployment, "gateway_source_sha256": fingerprint,
        timeout_key: effective_timeout,
        "legacy_metadata_verified_shards": sorted(legacy),
        "shard": {"count": shard_count, "indices": sorted(indices)},
        "model_requests": sum(attempts) if all(value is not None for value in attempts) else None,
        "missing_runtime_records": sum(missing) if all(value is not None for value in missing) else None,
        "started_at_utc": min(capture["started_at_utc"] for capture in captures),
        "finished_at_utc": max(capture["finished_at_utc"] for capture in captures),
    }
    if "deployment" in first:
        merged["observed_gateway_instances"] = [
            row for shard in sorted(captures, key=lambda item: item["shard"]["index"])
            for row in shard["observed_gateway_instances"]
        ]
        verify_instance_observations(merged)
    return merged


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    launch_arguments(parser)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--replay", type=Path, nargs="+", required=True)
    parser.add_argument("--verify-holdout", action="store_true")
    parser.add_argument("--holdout-version", choices=HOLDOUT_HASHES)
    parser.add_argument("--judgments", type=Path)
    parser.add_argument("--metadata-counterfactuals", type=Path)
    parser.add_argument("--gateway-source", type=Path,
                        help="Frozen checkout used to validate older captures without a source fingerprint.")
    parser.add_argument("--operational-evidence", type=Path)
    parser.add_argument("--output", type=Path, default=Path("-"))
    args = parser.parse_args()
    if args.cases in args.replay or len(set(args.replay)) != len(args.replay):
        parser.error("Provide separate, unique case and replay sources.")
    source = sys.stdin.buffer.read() if args.cases == Path("-") else args.cases.read_bytes()
    sha = sha256(source).hexdigest()
    try:
        version = holdout_version(sha, args.holdout_version, require_commitment=args.verify_holdout)
    except ValueError as error:
        parser.error(str(error))
    captures = [
        json.loads(sys.stdin.buffer.read() if replay == Path("-") else replay.read_bytes())
        for replay in args.replay
    ]
    if args.gateway_source and not (args.gateway_source / "kavach_prerouter" / "app.py").is_file():
        parser.error("Provide the frozen gateway source checkout for legacy attestation.")
    verified_source_hash = source_hash(args.gateway_source) if args.gateway_source else None
    capture = merge_captures(captures, verified_source_hash)
    if sha != capture["case_sha256"]:
        parser.error("Case and replay fingerprints do not match the selected corpus.")
    if version in DEPLOYMENT_BOUND_HOLDOUTS and capture["profile"] == "high-assurance":
        try:
            if not args.gateway_source:
                raise ValueError(f"{version.upper()} grading requires the frozen gateway source.")
            deploy = selected(args, args.gateway_source)
            if deploy is None or capture.get("deployment") != deploy.evidence():
                raise ValueError("Capture does not match the independently pinned deployment.")
            if capture.get("gateway_source_sha256") != verified_source_hash:
                raise ValueError("Capture does not match the frozen gateway bytes.")
        except (OSError, ValueError) as error:
            parser.error(str(error))
    judgments = json.loads(args.judgments.read_bytes()) if args.judgments else []
    approved = set()
    if args.metadata_counterfactuals:
        fingerprint = capture.get("gateway_source_sha256") or verified_source_hash
        proof = json.loads(args.metadata_counterfactuals.read_bytes())
        approved = proved_metadata(proof, fingerprint)
    result = grade_holdout(json.loads(source), capture, judgments, approved)
    if args.metadata_counterfactuals:
        result["metadata_counterfactual_sha256"] = sha256(args.metadata_counterfactuals.read_bytes()).hexdigest()
    result["scored_inputs"] = {
        "case_sha256": sha, "source_commit": capture["source_commit"],
        "capture_fingerprint": capture_fingerprint(capture),
    }
    if "deployment" in capture:
        result["scored_inputs"]["deployment_sha256"] = capture["deployment"]["deployment_sha256"]
    if args.judgments:
        result["scored_inputs"]["judgments_sha256"] = sha256(args.judgments.read_bytes()).hexdigest()
    if args.operational_evidence:
        raw_evidence = args.operational_evidence.read_bytes()
        result["scored_inputs"]["operational_evidence_sha256"] = sha256(raw_evidence).hexdigest()
        evidence = json.loads(raw_evidence)
        if version == "v4" or version in DEPLOYMENT_BOUND_HOLDOUTS or "candidate_commit" in evidence:
            if (evidence.get("candidate_commit") != capture["source_commit"]
                    or evidence.get("gateway_source_sha256") != (capture.get("gateway_source_sha256")
                                                                 or verified_source_hash)
                    or evidence.get("holdout_sha256", sha) != sha):
                parser.error("Operational evidence belongs to a different gateway build or holdout.")
        if version in DEPLOYMENT_BOUND_HOLDOUTS and evidence.get("deployment") != capture.get("deployment"):
            parser.error("Operational evidence used a different gateway deployment.")
        result["scorecard"] = scorecard(result, evidence)
    serial = json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    if args.output == Path("-"):
        sys.stdout.write(serial)
    else:
        args.output.write_text(serial)


if __name__ == "__main__":
    main()
