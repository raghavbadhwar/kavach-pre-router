"""Mark explicit label/value layouts without moving original value offsets."""

from collections.abc import Callable, Mapping
import re
import unicodedata


_PAIR_ROW = re.compile(r"[ \t]*\|(?P<label>[^|\r]{1,96})\|(?P<value>[^|\r]{1,128})\|[ \t\r]*")
_LABEL_LINE = re.compile(
    r"[ \t]*(?:(?P<bullet>[-+*]|[0-9]{1,3}\))[ \t]+)?"
    r"(?P<label>[^:=：\r]{1,96})(?P<separator>[:=：])(?P<value>[^\r]*)\r?"
)
_MARKDOWN_HEADING = re.compile(r"^#{1,6}[ \t]+")
_SECTION_RULE = re.compile(r"(?:-{3,}|\*{3,}|_{3,})")


class UntrustedLayout(Exception):
    """A typed layout appears beneath a non-operative source heading."""


def _label(match: re.Match, roles: Mapping[str, str]) -> tuple[str | None, list[int]]:
    raw = match["label"]
    name = raw.strip()
    start = match.start("label") + len(raw) - len(raw.lstrip())
    markup = []
    if name.startswith(("**", "__")):
        marker = name[:2]
        if name.endswith(marker) and len(name) > 4:
            markup = [start, start + len(name) - 2]
            name = name[2:-2].strip()
        elif match.re is _LABEL_LINE and match["value"].startswith(marker):
            markup = [start, match.start("value")]
            name = name[2:].strip()
    key = unicodedata.normalize("NFC", name).casefold()
    return roles.get(key), markup


def normalize_labeled_layout(
    text: str, roles: Mapping[str, str], scalar: Callable[[str, str], bool],
    *, nonoperative_heading: Callable[[str], bool] | None = None,
) -> str:
    """Recognize exact two-column rows, list labels, and adjacent scalar lines."""
    if "\n" not in text and "|" not in text and not any(mark in text for mark in ("*", "__", "：")):
        return text
    lines = text.split("\n")
    join = set()
    nonoperative = False
    for index, line in enumerate(lines):
        title = line.strip()
        if nonoperative_heading and title:
            marked = _MARKDOWN_HEADING.match(title)
            if marked:
                title = title[marked.end():].rstrip("#").rstrip()
            if title.startswith(("**", "__")) and title.endswith(title[:2]):
                title = title[2:-2]
            if nonoperative_heading(title):
                nonoperative = True
                continue
        if not title or nonoperative and _SECTION_RULE.fullmatch(title):
            continue
        table = _PAIR_ROW.fullmatch(line)
        claim = table or _LABEL_LINE.fullmatch(line)
        if claim is None:
            nonoperative = False
            continue
        field, markup = _label(claim, roles)
        if field is None:
            if not table:
                nonoperative = False
            continue
        if nonoperative:
            raise UntrustedLayout
        if len(line) > 256:
            continue
        value = claim["value"]
        if claim.start("value") in markup:
            value = value[2:]
        value = value.strip()
        # A named field with malformed or quoted data is still an assignment.
        # Retain the delimiter so the role parser must evaluate that claim.
        if not table and not value and index + 1 < len(lines) and scalar(field, lines[index + 1].strip()):
            join.add(index)
        rendered = list(line)
        for start in markup:
            rendered[start:start + 2] = "  "
        if table:
            rendered[claim.start("label") - 1] = " "
            rendered[claim.end("label")] = ":"
            rendered[claim.end("value")] = " "
        else:
            if claim["bullet"]:
                start, end = claim.span("bullet")
                rendered[start:end] = " " * (end - start)
            rendered[claim.start("separator")] = ":"
        lines[index] = "".join(rendered)
    return "".join(
        line + (" " if index in join else "\n" if index + 1 < len(lines) else "")
        for index, line in enumerate(lines)
    )
