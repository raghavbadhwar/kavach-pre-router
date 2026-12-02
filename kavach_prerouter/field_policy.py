"""Optional offline operator policy for the structural gateway profile."""

import argparse
import json
import os
import re
import stat
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from . import protocol
from .dispatch_guard import check_review_request
from .errors import GatewayError
from .json_input import MAX_JSON_BYTES, strict_loads
from .protection import TOKEN_PREFIX, prepare_request
from .structural_packs import PACK_VERSIONS, protected_field


_TOOL_NAME = re.compile(r"[a-zA-Z0-9_-]{1,64}")
_FIELD = re.compile(r"[a-z][a-z0-9_]{0,63}")


@dataclass(frozen=True, slots=True)
class FieldPolicy:
    version: str
    aliases: dict
    tools: frozenset | None = None
    action: str = "tokenize"

    @classmethod
    def load(cls, path):
        if path is None:
            return cls("default", {})
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as reader:
                status = os.fstat(reader.fileno())
                if not stat.S_ISREG(status.st_mode) or status.st_mode & 0o077:
                    raise ValueError
                raw = reader.read(16_385)
            if not 0 < len(raw) <= 16_384:
                raise ValueError
            data = strict_loads(raw)
            if (not isinstance(data, dict) or type(data.get("schema_version")) is not int
                    or data["schema_version"] != 1
                    or not data.keys() <= {"schema_version", "field_aliases", "allowed_tools", "action"}):
                raise ValueError
            fields = data.get("field_aliases", {})
            tools = data.get("allowed_tools")
            action = data.get("action", "tokenize")
            if (not isinstance(fields, dict) or len(fields) > 128
                    or any(not _FIELD.fullmatch(alias) or protected_field(alias) == alias
                           or not isinstance(kind, str) or protected_field(kind) != kind
                           for alias, kind in fields.items())
                    or "allowed_tools" in data and (not isinstance(tools, list) or len(tools) > 128
                         or any(not isinstance(name, str) or not _TOOL_NAME.fullmatch(name) for name in tools)
                         or len(set(tools)) != len(tools))
                    or action not in ("tokenize", "redact", "aliases")):
                raise ValueError
        except (OSError, ValueError, TypeError, RecursionError):
            raise GatewayError(500, "invalid_field_policy") from None
        return cls(sha256(raw).hexdigest(), fields, None if tools is None else frozenset(tools), action)

    def field(self, name: str) -> str | None:
        return self.aliases.get(name.strip().lower().replace("-", "_")) or protected_field(name)

    def check_request(self, body):
        if self.tools is None:
            return
        seen = set()

        def check_name(name):
            if not isinstance(name, str) or name not in self.tools:
                raise GatewayError(403, "tool_not_allowed")

        def tool(entry):
            if entry.get("type") != "function":
                raise GatewayError(403, "tool_not_allowed")
            function = entry.get("function", entry)
            check_name(function.get("name") if isinstance(function, dict) else None)

        for entry in body.get("tools", []) if isinstance(body.get("tools", []), list) else []:
            if isinstance(entry, dict):
                tool(entry)
        choice = body.get("tool_choice")
        if isinstance(choice, dict):
            tool(choice)
        entries = body.get("messages", body.get("input"))
        if not isinstance(entries, list):
            return
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            calls = entry.get("tool_calls")
            if isinstance(calls, list):
                for call in calls:
                    if isinstance(call, dict):
                        tool(call)
                        if isinstance(call.get("id"), str):
                            seen.add(call["id"])
            if entry.get("type") == "function_call":
                check_name(entry.get("name"))
                if isinstance(entry.get("call_id"), str):
                    seen.add(entry["call_id"])
            if entry.get("type") == "function_call_output" or entry.get("role") == "tool":
                ref = entry.get("call_id", entry.get("tool_call_id"))
                if not isinstance(ref, str) or ref not in seen:
                    raise GatewayError(403, "tool_not_allowed")

    def check_response(self, body):
        if self.tools is None or not isinstance(body, dict):
            return
        items = list(body.get("output", [])) if isinstance(body.get("output"), list) else []
        for choice in body.get("choices", []) if isinstance(body.get("choices"), list) else []:
            if not isinstance(choice, dict):
                continue
            entry = choice.get("message", choice.get("delta", {}))
            if isinstance(entry, dict) and isinstance(entry.get("tool_calls"), list):
                items.extend(entry["tool_calls"])
        if isinstance(body.get("item"), dict):
            items.append(body["item"])
        response = body.get("response")
        if isinstance(response, dict) and isinstance(response.get("output"), list):
            items.extend(response["output"])
        for item in items:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "function_call":
                name = item.get("name")
            elif item.get("type") == "function" and isinstance(item.get("function"), dict):
                name = item["function"].get("name")
            else:
                continue
            if not isinstance(name, str) or name not in self.tools:
                raise GatewayError(502, "tool_not_allowed")


def preview(path, body, policy, *, require_review=False):
    """Analyze a synthetic fixture without authenticating or opening attachments."""
    if require_review:
        check_review_request(["required"])
    values = {}
    spans = 0
    file_references = 0

    def render(plan):
        nonlocal spans
        spans += len(plan.ranges)

        def replacement(value, is_name):
            index = values.setdefault(value, len(values))
            if policy.action == "redact" or policy.action == "aliases" and not is_name:
                return "[REDACTED]"
            return f"{TOKEN_PREFIX}{index:032x}>"

        return plan.render(replacement)

    def resolve_file(file_id):
        nonlocal file_references
        file_references += 1
        return file_id

    prepare_request(path, body, policy, render, resolve_file)
    return {"protected_values": len(values), "protected_spans": spans,
            "file_references_unverified": file_references}


def main():
    parser = argparse.ArgumentParser(description="Preview an offline policy against a fictional SDK request.")
    parser.add_argument("--policy", required=True)
    parser.add_argument("--synthetic-request", type=Path, required=True)
    parser.add_argument("--endpoint", choices=[protocol.CHAT, protocol.RESPONSES, protocol.EMBEDDINGS])
    parser.add_argument("--require-review", action="store_true", help="Preview an explicit caller hold.")
    args = parser.parse_args()
    try:
        policy = FieldPolicy.load(args.policy)
        with args.synthetic_request.open("rb") as source:
            raw = source.read(MAX_JSON_BYTES + 1)
        if len(raw) > MAX_JSON_BYTES:
            parser.error("Synthetic fixture exceeds the request limit.")
        body = strict_loads(raw.decode("utf-8"))
        if not isinstance(body, dict):
            raise ValueError
        path = args.endpoint or (protocol.CHAT if "messages" in body else protocol.RESPONSES)
        report = preview(path, body, policy, require_review=args.require_review)
    except GatewayError as error:
        parser.exit(1, f"Policy rejected the fixture ({error.code}).\n")
    except (OSError, ValueError, RecursionError):
        parser.exit(1, "Could not read a valid synthetic JSON fixture.\n")
    print(json.dumps({"policy_version": policy.version, "packs": PACK_VERSIONS, "action": policy.action,
                      "tool_policy_enabled": policy.tools is not None, **report}))


if __name__ == "__main__":
    main()
