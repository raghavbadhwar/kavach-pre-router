"""Optional offline operator policy for the structural gateway profile."""

import argparse
import json
import os
import re
import stat
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from .errors import GatewayError
from .structural_packs import protected_field


_TOOL_NAME = re.compile(r"[a-zA-Z0-9_-]{1,64}")
_FIELD = re.compile(r"[a-z][a-z0-9_]{0,63}")


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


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
            data = json.loads(raw, object_pairs_hook=_unique)
            if (not isinstance(data, dict) or type(data.get("schema_version")) is not int
                    or data["schema_version"] != 1
                    or not data.keys() <= {"schema_version", "field_aliases", "allowed_tools", "action"}):
                raise ValueError
            fields = data.get("field_aliases", {})
            tools = data.get("allowed_tools")
            action = data.get("action", "tokenize")
            if (not isinstance(fields, dict) or len(fields) > 128
                    or any(not _FIELD.fullmatch(alias) or protected_field(alias)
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
        return protected_field(name) or self.aliases.get(name.strip().lower().replace("-", "_"))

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


def main():
    parser = argparse.ArgumentParser(description="Preview an offline policy against a fictional SDK request.")
    parser.add_argument("--policy", required=True)
    parser.add_argument("--synthetic-request", type=Path, required=True)
    args = parser.parse_args()
    from .app import required_request_values

    policy = FieldPolicy.load(args.policy)
    with args.synthetic_request.open("rb") as source:
        raw = source.read(2_000_001)
    if len(raw) > 2_000_000:
        parser.error("Synthetic fixture exceeds the request limit.")
    try:
        body = json.loads(raw, object_pairs_hook=_unique)
        if not isinstance(body, dict):
            raise ValueError
        policy.check_request(body)
        facts = required_request_values(body, policy.field)
    except (ValueError, GatewayError, RecursionError):
        parser.exit(1, "Policy rejected the fixture.\n")
    print(json.dumps({"policy_version": policy.version, "action": policy.action,
                      "protected_values": len(facts), "tool_policy_enabled": policy.tools is not None}))


if __name__ == "__main__":
    main()
