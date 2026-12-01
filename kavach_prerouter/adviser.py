"""Optional advisers consume only an allowlisted verifier projection."""

import math

from .errors import GatewayError
from .observability import audit_event

LOCAL_DECIDER_MODEL = "pplx-decider-flash-v1.2"
EXTERNAL_DECIDER_MODEL = "pplx-decider-flash-v1.3"
LOCAL_STRUCTURED_MODEL = "qwen3:1.7b"
BACKENDS = {
    "local-structured": (LOCAL_STRUCTURED_MODEL, "/api/generate", "local"),
    "local-decider": (LOCAL_DECIDER_MODEL, "/v1/decisions", "local"),
    "synthetic-external": (EXTERNAL_DECIDER_MODEL, "/v1/decisions", "hosted"),
}
STATUSES = {"verified", "exception", "rejected", "computed"}
UNITS = {"rupees", "ratio", "basis points", "text"}
QUESTIONS = {
    "disposition": {
        "type": "choice",
        "instructions": "Assess the status fields of this deterministic review record only.",
        "criteria": {
            "a": "Hold because the record contains an exception or rejected claim.",
            "b": "Advance to human review because evidence has no blocking item.",
            "c": "Abstain because the record is insufficient or ambiguous.",
        },
    },
}
OPINION_SCHEMA = {
    "type": "object",
    "required": ["recommendation", "evidenceIds"],
    "additionalProperties": False,
    "properties": {
        "recommendation": {"type": "string", "enum": ["HOLD", "PROCEED", "ABSTAIN"]},
        "evidenceIds": {"type": "array", "maxItems": 5, "items": {"type": "string"}},
    },
}


def valid_projection(state):
    if not isinstance(state, dict) or set(state) != {"evidence", "issueCount", "omitted"}:
        return False
    if any(type(state[key]) is not int or not 0 <= state[key] <= 10_000 for key in ("issueCount", "omitted")):
        return False
    evidence = state["evidence"]
    return isinstance(evidence, list) and len(evidence) <= 60 and all(
        isinstance(row, dict) and set(row) == {"id", "status", "unit"} and
        row["id"] == f"E{index}" and isinstance(row["status"], str) and row["status"] in STATUSES and
        isinstance(row["unit"], str) and row["unit"] in UNITS
        for index, row in enumerate(evidence, 1)
    )


def validate_decisions_payload(payload):
    return (
        isinstance(payload, dict) and set(payload) == {"model", "state", "questions"}
        and payload["model"] == EXTERNAL_DECIDER_MODEL
        and valid_projection(payload["state"])
        and payload["questions"] == QUESTIONS
    )


def parse_probabilities(body, evidence):
    answer = body["answers"]["disposition"]
    probabilities = answer["probabilities"]
    choice = answer["choice"]
    if answer.get("type") != "choice" or choice not in ("a", "b", "c"):
        return None, None
    if set(probabilities) != {"a", "b", "c"} or any(
        type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1
        for value in probabilities.values()
    ):
        return None, None
    best = probabilities[choice]
    if choice == "c" or best < 0.75 or abs(sum(probabilities.values()) - 1) > 0.01 or best != max(probabilities.values()):
        return None, best
    statuses = {"exception", "rejected"} if choice == "a" else {"verified", "computed"}
    ids = [row["id"] for row in evidence if row["status"] in statuses][:5]
    return ({"recommendation": "HOLD" if choice == "a" else "PROCEED", "evidenceIds": ids} if ids else None), best


def parse_opinion(opinion, evidence):
    if not isinstance(opinion, dict) or set(opinion) != {"recommendation", "evidenceIds"}:
        return None
    ids = opinion["evidenceIds"]
    known = {row["id"] for row in evidence}
    if (opinion["recommendation"] not in ("HOLD", "PROCEED") or not isinstance(ids, list) or
            not 1 <= len(ids) <= 5 or any(not isinstance(item, str) or item not in known for item in ids)
            or len(set(ids)) != len(ids)):
        return None
    return opinion


async def advise(scope, payload, sender):
    from json import dumps, loads

    backend = payload.get("backend")
    state = {key: value for key, value in payload.items() if key != "backend"}
    if not isinstance(backend, str) or backend not in BACKENDS or not valid_projection(state):
        audit_event("dispatch", "denied", route="/v1/decisions")
        raise GatewayError(400, "invalid_adviser_projection")
    model, path, transport = BACKENDS[backend]
    if backend == "synthetic-external" and (scope.policy != "CLOUD_ALLOWED" or not scope.synthetic):
        audit_event("dispatch", "denied", route="/v1/decisions")
        raise GatewayError(403, "external_forbidden")

    if backend == "local-structured":
        outbound = {
            "model": model, "stream": False, "think": False, "format": OPINION_SCHEMA,
            "system": (
                "Advise on the deterministic review record using only the listed evidence handles. "
                "Return HOLD for blockers, PROCEED for human review, or ABSTAIN if uncertain."
            ),
            "prompt": dumps(state, separators=(",", ":")),
            "options": {"temperature": 0, "num_predict": 180},
        }
    else:
        outbound = {"model": model, "state": state, "questions": QUESTIONS}

    result = {"state": "abstained", "model": model, "transport": transport,
              "projectedBytes": len(dumps(outbound, separators=(",", ":")).encode()) if transport == "hosted" else 0}
    try:
        response = await sender.request(scope, "POST", path, json=outbound, backend=backend)
    except GatewayError as error:
        if error.status in (401, 403):
            raise
        return {**result, "state": "unavailable"}

    try:
        body = response.json()
        if backend == "local-structured":
            opinion = parse_opinion(loads(body["response"]), state["evidence"])
        else:
            opinion, probability = parse_probabilities(body, state["evidence"])
            if probability is not None:
                result["probability"] = probability
        if opinion:
            return {**result, "state": "accepted", **opinion}
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
        pass
    return result
