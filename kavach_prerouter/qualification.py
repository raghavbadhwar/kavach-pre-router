"""Transform a supported API request into the closed task projection."""

import json
import re

from . import protocol
from .errors import GatewayError
from .policy import ReviewRequired
from .review import Wire, json_bytes
from .protection import TOKEN, TOKEN_PREFIX, analyze_text


_INSTRUCTIONS = {
    "affordability": (
        "Return exactly these keys in order: currency, total_payment, remaining_income. "
        "Copy currency. Add existing_payment and proposed_payment for total_payment. "
        "Subtract total_payment from monthly_income for remaining_income. "
        "Write final integer amounts only. Omit formulas, working and explanations."
    ),
    "payment-summary": "Return currency and proposed_payment unchanged.",
    "deadline": (
        "Return days_until_deadline as the number of calendar days from filing_date to deadline_date. "
        "When the dates are equal the answer is zero."
    ),
    "filing-status": "Return filing_date unchanged.",
    "schedule": (
        "Return appointment_date unchanged and end_time as start_time plus duration_minutes. "
        "Use 24-hour HH:MM format for end_time on the same calendar day."
    ),
    "reminder": "Return appointment_date and start_time unchanged.",
}


def task_instruction(task):
    return (
        "Use only the supplied JSON facts. Return one JSON object without markdown. "
        + _INSTRUCTIONS[task]
    )


_REFERENCE = re.compile(
    r"(?:^|(?<=[\n;।!])|(?<=\.)(?=\s))"
    r"(?P<cue>[ \t]*(?:reference|संदर्भ)[ \t]*[:=][ \t]*)"
    r"(?P<value>.*?)(?=[\n;।!]|\.(?=\s|$)|$)", re.IGNORECASE | re.MULTILINE,
)


def task_text(text, scope, vault, policy):
    if TOKEN_PREFIX in text:
        raise GatewayError(422, "reserved_placeholder")

    def protected_reference(match):
        reference = vault.mask(scope, match["value"].strip())
        if not TOKEN.fullmatch(reference):
            raise ReviewRequired
        return match["cue"] + reference

    # The explicit reference is the only field carrying an auth-scoped token.
    # Read task facts from the local source before running structural detection
    # on the result, since an incidental detector match can erase a fact cue.
    # Both supported labels have a fixed spelling. The common ASCII path can
    # skip a document-wide anchored search when the label is absent.
    if not text.isascii() or "reference" in text.lower():
        text = _REFERENCE.sub(protected_reference, text)
    projection = policy.project(text, scope.domain, scope.task)
    fields = json.loads(projection)
    fields.pop("reference", None)
    if any(analyze_text(str(value)).ranges for value in fields.values()):
        raise ReviewRequired
    return projection


def file_qualification(scope, version, destination):
    return {"domain": scope.domain, "task": scope.task, "version": version,
            "destination": destination}


def model_source(path, payload, resolve_file):
    # Validate all fields, but defer looking up files until the task has one
    # operative source. The review context retains caller-side identifiers.
    source = protocol.prepare(path, payload, lambda text: text, lambda file_id: file_id)
    operation = {"path": path, "model": source["model"]}
    if "stream" in source:
        operation["stream"] = source["stream"]

    if path == protocol.EMBEDDINGS:
        return operation, source["input"], [], None

    source_key = "messages" if path == protocol.CHAT else "input"
    history = source[source_key]
    if isinstance(history, str):
        return operation, history, [], None
    submitted = [item["content"] for item in history if item.get("role") == "user"]
    context = {source_key: history}
    if len(submitted) != 1:
        return operation, None, [], context
    content = submitted[0]
    if isinstance(content, list):
        if len(content) != 1:
            return operation, None, [], context
        part = content[0]
        if part["type"] == "file":
            reference = resolve_file(part["file"]["file_id"])
            return operation, "", [{"type": "file", "file": {"file_id": reference}}], None
        if part["type"] == "input_file":
            reference = resolve_file(part["file_id"])
            return operation, "", [{"type": "input_file", "file_id": reference}], None
        content = part["text"]
    # Role provenance survives into a local review if the single selected
    # source needs one. Tool calls and results do not ground task facts.
    return operation, content, [], context if len(history) > 1 else None


def model_wire(operation, source, files, scope, vault, policy, *, file_projection=None):
    payload = {key: value for key, value in operation.items() if key != "path"}
    path = operation["path"]
    if path == protocol.EMBEDDINGS:
        value = ([task_text(text, scope, vault, policy) for text in source]
                 if isinstance(source, list) else task_text(source, scope, vault, policy))
        payload["input"] = value
        payload["encoding_format"] = "float"
    else:
        # A verified file has already been reduced to the very same task
        # schema and tagged to this policy version and provider.
        if not source and files:
            projection = None
        else:
            projection = task_text(source, scope, vault, policy)
        instruction = task_instruction(scope.task)
        # Text-only streams are framed only after the complete upstream
        # result is checked. Fix the provider mode before computing any digest.
        if payload.get("stream") is True and (not files or file_projection is not None):
            payload["stream"] = False
        payload["temperature"] = 0
        if path == protocol.CHAT:
            payload["max_tokens"] = 128
            content = projection
            if files:
                content = ([{"type": "text", "text": projection}] if projection else []) + files
            payload["response_format"] = {"type": "json_object"}
            payload["messages"] = [
                {"role": "system", "content": instruction},
                {"role": "user", "content": content},
            ]
        elif path == protocol.RESPONSES:
            payload["max_output_tokens"] = 128
            payload["instructions"] = instruction
            payload["text"] = {"format": {"type": "json_object"}}
            payload["input"] = (
                [{"type": "message", "role": "user", "content": (
                    ([{"type": "input_text", "text": projection}] if projection else []) + files
                )}] if files else projection
            )
        else:
            raise GatewayError(400, "unsupported_qualification_route")
    return Wire("application/json", json_bytes(payload), protected_text=file_projection)


def review_wire(operation, text, scope, vault, policy, document_wire):
    try:
        if operation["path"] == "/v1/files":
            return document_wire(operation, task_text(text, scope, vault, policy))
        return model_wire(operation, text, [], scope, vault, policy)
    except ReviewRequired:
        raise GatewayError(422, "unsafe_review_edit") from None
