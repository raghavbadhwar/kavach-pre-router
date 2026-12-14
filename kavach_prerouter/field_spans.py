"""English scalar declarations and delimited tables, in original source offsets."""

from itertools import chain
import json
import re

from .errors import GatewayError
from .structural_packs import protected_field

_FIELDS = {
    "address": "address|home address|postal address|residential address|mailing address|billing address|"
               "shipping address|street address|private address|address line 1|address line 2",
    "profile": "blood type|blood group|gender|gender identity|sexual orientation|religion|religious belief|"
               "race ethnicity|ethnicity|political affiliation|occupation|employment status|education level",
    "name": "name|first name|middle name|last name|full name|given name|family name|surname|legal name|"
            "personal name|contact name|person name|recipient name|cardholder name|private alias|"
            "confidential alias|internal alias|private codename|confidential codename|internal codename|private code name",
    "id": "vin|vehicle identification number|internal id|internal identifier|staff id|customer id|client id|student id|person id|"
          "subscriber id|policy number|passport number|passport no|national id|license number|"
          "driver license number|social security number|ssn|date of birth|dob|postal code|zip code|"
          "vat id|vat number|tax id|tax number|license plate|device identifier|biometric identifier|"
          "health plan beneficiary number|certificate license number|vehicle identifier",
    "credential": "username|user name|user id|login id|password|password hash|hashed password|passphrase|access key|api key|"
                  "secret key|access token|refresh token|client secret|pin|otp|passcode|cvv|cvc|recovery code|backup code|cookie|http cookie|set cookie",
}
_KINDS = {name: kind for kind, names in _FIELDS.items() for name in names.split("|")}
# Match complete labels, never the "name" suffix of "file name".
_KEY = re.compile(
    r"""(?:"(?P<key>(?:\\.|[^"\\\r\n]){1,160})"|"""
    r"""(?<![\w-])(?:__)?(?P<label>[A-Za-z][\w-]{0,36}(?:[ \t]+[\w-]{1,24}){0,3})"""
    r"""(?:\*\*|__|["'`])?)[ \t]*[:=：][ \t]*(?:\*\*|__)?[ \t]*"""
)
_QUOTED = re.compile(r""""(?P<double>(?:\\.|[^"\\\r\n])*)"|'(?P<single>[^'\r\n]*)'|`(?P<code>[^`\r\n]*)`""")
_STOP = re.compile(r"""[;|\r\n}\]]|[.!?](?=\s|$)|,\s*["']?[\w -]{1,40}["']?\s*[:=]""")
_CELL = re.compile(r'(?:^|,)[ \t]*(?:"(?P<quoted>(?:[^"]|"")*)"|(?P<bare>[^,]*))')
_RULE = re.compile(r":?-{3,}:?")
_DIVIDER = re.compile(r"\|?\s*:?-{3,}:?\s*\|\s*:?-{3,}:?\s*\|?")


def canonical_label(label):
    label = re.sub("([a-z])([A-Z])", r"\1 \2", label.strip(" *\t_`\"'"))
    return re.sub(r"[ _\t-]+", " ", label).casefold()


def _kind(label):
    label = canonical_label(label)
    if label in _KINDS:
        return _KINDS[label]
    field = protected_field(label)
    if field:
        if field.endswith("_address"):
            return "address"
        return "name" if field.endswith("_name") or field == "person_alias" else "id"
    return None


def _inline(text, classify):
    if not any(marker in text for marker in ":=："):
        return
    for match in _KEY.finditer(text):
        label = match["label"] or match["key"]
        if "\\" in label:
            try:
                label = json.loads('"' + label + '"')
            except ValueError:
                continue
        kind = classify(label)
        if not kind:
            continue
        start = match.end()
        if kind == "declared" and match["key"]:
            while start < len(text) and text[start].isspace():
                start += 1
        quoted = _QUOTED.match(text, start)
        if quoted:
            yield quoted.span(quoted.lastgroup)
            continue
        if kind == "declared":
            # A declared field is a scalar, never just the first word of a
            # value. Refuse containers, dangling quotes and ambiguous lines.
            raw = text[start:start + 513]
            if raw.startswith(("{", "[", '"', "'", "`")):
                raise GatewayError(422, "unverified_protected_value")
            if match["key"]:
                raw = re.split(r"[,}\]\r\n]", raw, maxsplit=1)[0]
            else:
                raw = re.split(r"[\r\n]", raw, maxsplit=1)[0]
            if len(raw) > 512:
                raise GatewayError(422, "unverified_protected_value")
            if raw.strip():
                yield start, start + len(raw.rstrip())
            continue
        if kind == "credential":
            # Sentence punctuation may itself be part of an unquoted password.
            value = re.match(r"[^\s,;|\]}]+", text[start:start + 513])
            if value:
                yield start, start + value.end()
            continue
        end = min(len(text), start + 513)
        for stop in _STOP.finditer(text, start, end):
            # Keep middle initials and common address abbreviations intact.
            if stop[0] == "." and kind in ("name", "address") and re.search(
                r"\b(?:[A-Z]|Dr|Mr|Mrs|Ms|St|Rd|Ave|Apt|P\.O)$", text[max(start, stop.start() - 6):stop.start()]
            ) and re.match(r"[ \t]+[A-Z0-9]", text[stop.end():stop.end() + 16]):
                continue
            end = stop.start()
            break
        raw = text[start:end]
        if raw.startswith(("{", "[")):
            continue
        if kind == "id":
            raw = re.split(r"[,]|[ \t]+(?=[A-Za-z]{2,}\b)", raw, maxsplit=1)[0]
        elif kind == "name":
            raw = re.split(r",|[ \t]+(?:and|for|with|who|will|was|has|is|in|on|at|must|should|can|works)\b", raw, maxsplit=1)[0]
        if raw.strip():
            yield start, start + len(raw.rstrip())


def _cells(line, sep):
    if sep == ",":
        return [m.span(m.lastgroup) for m in _CELL.finditer(line)]
    edges = [-1, *(i for i, c in enumerate(line) if c == sep), len(line)]
    cells = [(a + 1, b) for a, b in zip(edges, edges[1:])]
    if sep == "|":
        if line.lstrip().startswith("|"):
            cells = cells[1:]
        if line.rstrip().endswith("|"):
            cells = cells[:-1]
    return cells


def _tables(text, classify, declared):
    if not any(sep in text for sep in "|\t,"):
        return
    columns = ()
    header = None
    vertical = False
    offset = 0
    rows = text.splitlines(keepends=True)
    iterator = iter(enumerate(rows))
    for row_num, row in iterator:
        base = offset
        offset += len(row)
        # Quotes escaped as "" contribute two characters and preserve parity.
        # Join physical lines only for a quoted cell under a declared label.
        csv_record = "," in row or (declared and columns and header[0] == ",")
        if csv_record and row.count('"') % 2 and (columns or classify(row.partition(",")[0])):
            for row_num, continuation in iterator:
                offset += len(continuation)
                if continuation.count('"') % 2:
                    break
            else:
                if declared or offset > base + len(row):
                    raise GatewayError(422, "unverified_protected_value")
            row = text[base:offset]
        line = row.rstrip("\r\n")
        sep = "|" if "|" in line else "\t" if "\t" in line else ","
        if columns and header[0] in line:
            sep = header[0]
        if declared and columns and line.strip() and header[0] not in line:
            raise GatewayError(422, "unverified_protected_value")
        if sep not in line:
            columns = ()
            vertical = False
            continue
        cells = _cells(line, sep)
        values = [line[a:b].strip() for a, b in cells]
        if sep == "|" and values and all(_RULE.fullmatch(v) for v in values):
            continue
        if declared and columns and len(cells) != header[1]:
            raise GatewayError(422, "unverified_protected_value")
        if columns and (sep, len(cells)) == header:
            indexes = columns
        else:
            if len(cells) < 2 or len(cells) > 128:
                if declared and any(classify(v) for v in values):
                    raise GatewayError(422, "unverified_protected_value")
                columns = ()
                continue
            if len(cells) == 2 and [v.casefold() for v in values] in (["field", "value"], ["key", "value"]):
                vertical = True
                columns = ()
                continue
            columns = tuple(i for i, v in enumerate(values) if classify(v))
            header = (sep, len(cells))
            if columns != (0,) or len(cells) != 2:
                continue
            # A two-column table may instead hold one labeled pair per row.
            if not vertical and row_num + 1 < len(rows):
                following = rows[row_num + 1].strip()
                if sep == "|" and _DIVIDER.fullmatch(following):
                    continue
                if declared and following:
                    continue
                if (sep != "|" and sep in following and not classify(following.partition(sep)[0])
                        and values[1].isalpha()):
                    continue
            columns = ()
            indexes = (1,)
        for i in indexes:
            a, b = cells[i]
            value = line[a:b]
            if declared and sep == "," and a and line[a - 1] == '"' and line[b:b + 1] == '"':
                if line[b + 1:].lstrip(" \t")[:1] not in ("", ","):
                    raise GatewayError(422, "unverified_protected_value")
            if value.strip():
                yield base + b - len(value.lstrip()), base + a + len(value.rstrip())


def spans(text, *, declared_fields=()):
    """Refuse oversized values rather than masking an arbitrary prefix."""
    def declared(label):
        return "declared" if canonical_label(label) in declared_fields else None

    classify = declared if declared_fields else _kind
    for start, end in chain(_inline(text, classify), _tables(text, classify, bool(declared_fields))):
        if end - start > 512:
            raise GatewayError(422, "unverified_protected_value")
        # Reply checks split at opaque tokens. The opening quote before a
        # restored token is a delimiter, not a newly generated value.
        if end > start and text[start:end] not in ('"', "'", "`"):
            yield start, end


def private_values(text, fields):
    """Collect request-only spellings, including decoded JSON and CSV values."""
    if not fields:
        return set()
    values = set()
    for start, end in spans(text, declared_fields=fields):
        raw = text[start:end]
        if not raw.strip():
            continue
        values.add(raw)
        if start and text[start - 1] == '"' and text[end:end + 1] == '"':
            if '""' in raw:
                values.add(raw.replace('""', '"'))
            elif "\\" in raw:
                try:
                    value = json.loads(text[start - 1:end + 1])
                    value.encode("utf-8")
                except ValueError:
                    raise GatewayError(422, "unverified_protected_value") from None
                if value.strip():
                    values.add(value)
        if len(values) > 128:
            raise GatewayError(422, "too_many_protected_values")
    return values
