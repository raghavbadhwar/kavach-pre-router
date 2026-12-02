"""Request-local protection decisions, independent of storage and transport."""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field

from maskflow_core import detect_patterns_only
from maskflow_pack_india import load_recognizers as load_india_recognizers
from maskflow_pack_india.patterns import GSTIN_RE, validate_gstin
from maskflow_pack_intl import load_recognizers as load_intl_recognizers

from . import protocol, structural_packs
from .dispatch_guard import check_declared_hold
from .errors import GatewayError
from .json_input import strict_loads


# Only the pinned patterns are registered. No model or ambient config is loaded.
load_india_recognizers()
load_intl_recognizers()

TOKEN_PREFIX = "<KAVACH_"
TOKEN = re.compile(r"<KAVACH_[0-9a-f]{32}>")


def require_hidden(text: str, protected) -> None:
    if protected and structural_packs.exact_spans(TOKEN.sub("\0", text), protected):
        raise GatewayError(422, "unverified_protected_value")


def _json_container(text):
    if text.lstrip().startswith(("{", "[")):
        try:
            return strict_loads(text)
        except (ValueError, RecursionError):
            pass
    return None


def _merge_ranges(ranges):
    merged = []
    for start, end in sorted(ranges):
        if merged and start < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return tuple(merged)


@dataclass(frozen=True, slots=True)
class TextPlan:
    text: str = field(repr=False)
    ranges: tuple[tuple[int, int], ...]
    names: frozenset[tuple[int, int]]

    def render(self, replacement: Callable[[str, bool], str]) -> str:
        if not self.ranges:
            return self.text
        parts, previous = [], 0
        for start, end in self.ranges:
            parts.extend((self.text[previous:start], replacement(self.text[start:end], (start, end) in self.names)))
            previous = end
        parts.append(self.text[previous:])
        return "".join(parts)


def analyze_text(text: str, *, protected=(), structural=False) -> TextPlan:
    if TOKEN_PREFIX in text:
        raise GatewayError(422, "reserved_placeholder")
    public = (
        structural_packs.calendar_spans(text) | structural_packs.false_person_initials(text)
        if structural else ()
    )
    ranges, names = [], set()
    for span in detect_patterns_only(text):
        bounds = (span.start, span.end)
        if span.entity_type == "PERSON_NAME":
            names.add(bounds)
            if bounds in public:
                continue
        ranges.append(bounds)
    # The contextual detector can select the PAN inside a checksum-valid GSTIN.
    if len(text) >= 15 and "Z" in text:
        ranges.extend(match.span() for match in GSTIN_RE.finditer(text) if validate_gstin(match.group()) is not None)
    if protected:
        ranges.extend(structural_packs.exact_spans(text, protected))
    return TextPlan(text, _merge_ranges(ranges), frozenset(names))


class Declarations:
    """Bind typed values before rendering and inspect each text only once."""

    def __init__(self, field_for=structural_packs.protected_field):
        self._field_for = field_for
        self._text_values = {}
        self._containers = {}

    def container(self, text):
        if text not in self._containers:
            self._containers[text] = _json_container(text)
        return self._containers[text]

    def text_values(self, text):
        if text not in self._text_values:
            check_declared_hold(text)
            self._text_values[text] = structural_packs.required_values(text)
        return self._text_values[text]

    def request_values(self, payload):
        values = set()

        def visit(node, depth):
            if depth > 64:
                raise GatewayError(400, "invalid_request")
            if isinstance(node, dict):
                for label, value in node.items():
                    if kind := self._field_for(label):
                        values.add(structural_packs.validated_value(value, kind))
                    else:
                        visit(value, depth + 1)
            elif isinstance(node, list):
                for item in node:
                    visit(item, depth + 1)
            elif isinstance(node, str):
                parsed = self.container(node)
                if parsed is None:
                    values.update(self.text_values(node))
                else:
                    visit(parsed, depth + 1)

        for field in ("messages", "input", "instructions"):
            visit(payload.get(field), 0)
        return frozenset(values)


def prepare_request(path: str, payload: dict, policy, render: Callable[[TextPlan], str],
                    resolve_file: protocol.TextTransform) -> dict:
    """Plan and render using the same field traversal for preview and dispatch."""
    policy.check_request(payload)
    declarations = Declarations(policy.field)
    protected = declarations.request_values(payload)
    rendered = {}

    def protect(text):
        if text not in rendered:
            values = protected | declarations.text_values(text)
            result = render(analyze_text(text, protected=values, structural=True))
            # Plain content can itself carry JSON. The protocol already checks
            # decoded literals in tools, but plain content preserves source bytes.
            if values and "\\" in text and declarations.container(text) is not None:
                decoded = _json_container(result)
                if decoded is None:
                    raise GatewayError(422, "unverified_protected_value")
                require_hidden(json.dumps(decoded, ensure_ascii=False), values)
            rendered[text] = result
        return rendered[text]

    outbound = protocol.prepare(path, payload, protect, resolve_file)
    if protected:
        require_hidden(json.dumps(outbound, ensure_ascii=False), protected)
    return outbound
