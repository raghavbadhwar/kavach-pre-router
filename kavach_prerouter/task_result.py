"""Verify the six closed task contracts using only the facts sent downstream."""

import json
from datetime import date, time

from . import protocol
from .errors import GatewayError


def projected_answer(task, wire, path):
    """Return a checkable answer for a single text or file projection."""
    if path not in (protocol.CHAT, protocol.RESPONSES):
        return None
    request = json.loads(wire.content)
    text = request["messages"][-1]["content"] if path == protocol.CHAT else request["input"]
    if not isinstance(text, str):
        text = wire.protected_text
    if text is None:
        return None
    return answer_from_facts(task, json.loads(text))


def answer_from_facts(task, facts):
    if task == "affordability":
        total = facts["existing_payment"] + facts["proposed_payment"]
        answer = {"currency": facts["currency"], "total_payment": total,
                  "remaining_income": facts["monthly_income"] - total}
    elif task == "deadline":
        interval = date.fromisoformat(facts["deadline_date"]) - date.fromisoformat(facts["filing_date"])
        answer = {"days_until_deadline": interval.days}
    elif task == "schedule":
        start = time.fromisoformat(facts["start_time"])
        minutes = (start.hour * 60 + start.minute + facts["duration_minutes"]) % 1440
        answer = {"appointment_date": facts["appointment_date"], "end_time": f"{minutes // 60:02d}:{minutes % 60:02d}"}
    elif task in {"payment-summary", "filing-status", "reminder"}:
        answer = facts.copy()
    else:
        raise GatewayError(500, "task_verifier_unavailable")
    if "reference" in facts:
        answer["reference"] = facts["reference"]
    return answer


def _unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Repeated answer field")
    return result


def answer_matches(text, expected):
    try:
        received = json.loads(text, object_pairs_hook=_unique_fields)
    except (ValueError, RecursionError):
        return False
    return (isinstance(received, dict) and received.keys() == expected.keys()
            and all(type(received[k]) is type(value) and received[k] == value for k, value in expected.items()))


def verified_reply(reply, path, task, expected, restore):
    if expected is None:
        reply["kavach_verification"] = {"task": task, "state": "unverified_multiple_sources"}
        return reply
    if path == protocol.CHAT:
        choices = reply.get("choices", [])
        if len(choices) != 1 or choices[0].get("finish_reason") != "stop":
            raise GatewayError(502, "incomplete_task_response")
        target, key = choices[0]["message"], "content"
        if target.get("refusal") or target.get("tool_calls"):
            raise GatewayError(502, "unverified_task_response")
    else:
        outputs = [item for item in reply.get("output", []) if item.get("type") == "message"]
        if reply.get("status") != "completed" or len(outputs) != 1:
            raise GatewayError(502, "incomplete_task_response")
        pieces = outputs[0].get("content", [])
        if len(pieces) != 1 or pieces[0].get("type") != "output_text":
            raise GatewayError(502, "unverified_task_response")
        target, key = pieces[0], "text"
    received_text = target.get(key)
    if not isinstance(received_text, str) or not received_text.strip():
        raise GatewayError(502, "incomplete_task_response")
    if "reference" in expected:
        expected = {**expected, "reference": restore(expected["reference"])}
    confirmed = answer_matches(received_text, expected)
    if not confirmed:
        target[key] = json.dumps(expected, ensure_ascii=False, separators=(",", ":"))
    reply["kavach_verification"] = {"state": "model_confirmed" if confirmed else "locally_corrected", "task": task}
    return reply
