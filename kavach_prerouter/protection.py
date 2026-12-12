"""Request-local protection decisions, independent of storage and transport."""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field

from maskflow_core import detect_patterns_only
from maskflow_pack_india import load_recognizers as load_india_recognizers
from maskflow_pack_india.patterns import GSTIN_RE, validate_gstin
from maskflow_pack_intl import load_recognizers as load_intl_recognizers

from . import person_context, protocol, structural_packs
from .dispatch_guard import check_declared_hold
from .errors import GatewayError
from .json_input import strict_loads


# Only the pinned patterns are registered. No model or ambient config is loaded.
load_india_recognizers()
load_intl_recognizers()

TOKEN_PREFIX = "<KAVACH_"
TOKEN = re.compile(r"<KAVACH_[0-9a-f]{32}>")


def require_hidden(text: str, protected, people=person_context.People()) -> None:
    if not protected and not people.names:
        return
    visible = TOKEN.sub("\0", text)
    if ((protected and structural_packs.exact_spans(visible, protected)) or
            person_context.spans(visible, people)):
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


# The final letter of an already protected ID can look like an initial
# before a short operational instruction in the following sentence.
_ID_ACTION = re.compile(
    r"[A-Z]\. (?:Ship|Send|Deliver|Report|Dispatch|Review|Order)(?= (?:today|tomorrow|ready|pending|now)\b)"
)


def analyze_text(text: str, *, protected=(), structural=False, people=None, extra_spans=(),
                 field_label=None) -> TextPlan:
    if TOKEN_PREFIX in text:
        raise GatewayError(422, "reserved_placeholder")
    public = (
        structural_packs.calendar_spans(text) | structural_packs.operational_name_spans(text) | person_context.public_spans(text)
        if structural else ()
    )
    ranges, names = list(extra_spans), set()
    id_ends = {b for a, b in ranges if 4 <= b - a <= 64 and any(c.isdigit() for c in text[a:b])}
    for span in detect_patterns_only(text):
        bounds = (span.start, span.end)
        if span.entity_type == "PERSON_NAME":
            names.add(bounds)
            if span.start + 1 in id_ends and (action := _ID_ACTION.match(text, span.start)) and action.span() == bounds:
                continue
            if bounds in public or bounds == field_label:
                continue
        ranges.append(bounds)
    if structural:
        personal = person_context.spans(text, person_context.discover(text) if people is None else people)
        names.update(personal)
        ranges.extend(personal)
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
        self._people = {}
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

    def people(self, text):
        if text not in self._people:
            self._people[text] = person_context.discover(text)
        return self._people[text]

    def request_values(self, payload):
        values = set()
        names, aliases = set(), set()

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
                    people = self.people(node)
                    names.update(people.names)
                    aliases.update(people.given_aliases)
                    if len(names) > structural_packs.MAX_PROTECTED_VALUES:
                        raise GatewayError(422, "too_many_protected_values")
                else:
                    visit(parsed, depth + 1)

        for field in ("messages", "input", "instructions"):
            visit(payload.get(field), 0)
        return frozenset(values), person_context.People(frozenset(names), frozenset(aliases))


def prepare_request(path: str, payload: dict, policy, render: Callable[[TextPlan], str],
                    resolve_file: protocol.TextTransform) -> dict:
    """Plan and render using the same field traversal for preview and dispatch."""
    policy.check_request(payload)
    declarations = Declarations(policy.field)
    protected, known_people = declarations.request_values(payload)
    rendered = {}

    def protect(text):
        if text not in rendered:
            values = protected | declarations.text_values(text)
            people = known_people | declarations.people(text)
            result = render(analyze_text(text, protected=values, structural=True, people=people))
            # Plain content can itself carry JSON. The protocol already checks
            # decoded literals in tools, but plain content preserves source bytes.
            if (values or people.names) and "\\" in text and declarations.container(text) is not None:
                decoded = _json_container(result)
                if decoded is None:
                    raise GatewayError(422, "unverified_protected_value")
                require_hidden(json.dumps(decoded, ensure_ascii=False), values, people)
            rendered[text] = result
        return rendered[text]

    outbound = protocol.prepare(path, payload, protect, resolve_file)
    if protected or known_people.names:
        require_hidden(json.dumps(outbound, ensure_ascii=False), protected, known_people)
    return outbound
