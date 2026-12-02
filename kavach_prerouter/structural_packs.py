"""Versioned structural protection for explicitly labeled opaque identifiers."""

import re
import unicodedata

from .errors import GatewayError


PACK_VERSIONS = {"common": 1, "india-financial": 1, "healthcare": 2, "employee": 2}
MAX_PROTECTED_VALUES = 256
MAX_PROTECTED_SPANS = 32_768

_LABELS = {
    "lab_record_code": (
        "lab record code", "laboratory record code", "प्रयोगशाला रिकॉर्ड कोड", "लैब रिकॉर्ड कोड", "lab record कोड",
    ),
    "member_id": ("member id", "member identification number", "सदस्य आईडी", "member आईडी"),
    "patient_id": ("patient id", "patient identification number", "मरीज़ आईडी", "रोगी आईडी", "patient आईडी"),
    "medical_record_number": (
        "medical record number", "mrn", "चिकित्सा रिकॉर्ड संख्या", "मेडिकल रिकॉर्ड नंबर", "medical record नंबर",
    ),
    "health_claim_id": ("health insurance claim id", "स्वास्थ्य बीमा दावा आईडी", "health claim आईडी"),
    "employee_id": ("employee id", "employee identification number", "कर्मचारी आईडी", "employee आईडी"),
    "payroll_id": ("payroll id", "payroll identification number", "वेतन आईडी", "पेरोल आईडी", "payroll आईडी"),
    "employee_pension_id": ("universal account number", "uan", "यूनिवर्सल अकाउंट नंबर", "uan नंबर"),
    "employee_insurance_id": ("esic insurance number", "ईएसआईसी बीमा संख्या", "esic बीमा नंबर"),
}
_FIELDS = {label: field for field, labels in _LABELS.items() for label in labels}
_SEPARATORS = re.compile(r"[ \t_-]+")
_LABEL = "(?:" + "|".join(
    r"[ \t_-]+".join(map(re.escape, name.split())) for name in sorted(_FIELDS, key=len, reverse=True)
) + ")"
_MARKUP = r"(?:\*\*|__|[\"'`”’»])?"
_DECLARATION = re.compile(
    rf"(?:^[ \t]*\|[ \t]*(?:\*\*|__)?{_LABEL}{_MARKUP}[ \t]*\|"
    rf"|(?<![\w\u0900-\u097f-]){_LABEL}{_MARKUP}[ \t]*[:=：][ \t]*(?:\*\*|__)?)"
    r"[ \t]*",
    re.IGNORECASE | re.MULTILINE,
)
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{2,46}[A-Za-z0-9]")
_RAW_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]*")
_END = re.compile(r"[ \t]*(?:[.,;!?।|]|[)\]}](?=[\s.,;!?।|)\]}]|$)|(?=[\r\n]|$))")
_QUOTED_END = re.compile(r"(?=[\s.,;!?।|)\]}]|$)")
_QUOTES = {'"': '"', "'": "'", "`": "`", "“": "”", "‘": "’", "«": "»", "「": "」", "『": "』"}


_MONTH_FIELD = re.compile(
    r"(?:^|[.,;।|])[ \t]*(?:(?P<label>(?:[A-Za-z-]+[ \t]+){0,3}month)"
    r"(?:[ \t]*[:=：|][ \t]*|[ \t]+is[ \t]+)"
    r"|(?:the[ \t]+)?(?:renewal|billing|reporting|appointment|filing|coverage|statement)[ \t]+month[ \t]+)"
    r"(?P<month>January|February|March|April|May|June|July|August|September|October|November|December)"
    r"(?=[ \t]*(?:[.,;।|]|$))",
    re.IGNORECASE | re.MULTILINE,
)
_PRIVATE_CALENDAR = re.compile(
    r"\b(?:birth|born|dob|name|surname|person|patient|employee|member|identity|private|confidential|"
    r"owner|client|customer|borrower|claimant|beneficiary|account[ \t]+holder)\b",
    re.IGNORECASE,
)


def calendar_month_spans(text: str) -> set[tuple[int, int]]:
    return {match.span("month") for match in _MONTH_FIELD.finditer(text)
            if not _PRIVATE_CALENDAR.search(match["label"] or "")}


def protected_field(label: str) -> str | None:
    """Identify a known class on a typed JSON or CSV field name."""
    return _FIELDS.get(_SEPARATORS.sub(" ", unicodedata.normalize("NFC", label.strip()).casefold()))


def validated_value(value: object) -> str:
    """Reject ambiguous declarations rather than masking a possible fragment."""
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise GatewayError(422, "unverified_protected_value")
    return value


def required_values(text: str) -> frozenset[str]:
    """Discover whole values in explicit prose and two-column Markdown labels."""
    source = text if text.isascii() else unicodedata.normalize("NFC", text)
    values = set()
    for label in _DECLARATION.finditer(source):
        start = label.end()
        closer = _QUOTES.get(source[start:start + 1])
        if closer:
            end = source.find(closer, start + 1)
            if end < 0 or not _QUOTED_END.match(source, end + 1):
                raise GatewayError(422, "unverified_protected_value")
            values.add(validated_value(source[start + 1:end]))
        else:
            match = _RAW_ID.match(source, start)
            if not match:
                raise GatewayError(422, "unverified_protected_value")
            end = match.end() - int(match[0].endswith("."))
            if not _END.match(source, end):
                raise GatewayError(422, "unverified_protected_value")
            values.add(validated_value(source[start:end]))
        if len(values) > MAX_PROTECTED_VALUES:
            raise GatewayError(422, "too_many_protected_values")
    return frozenset(values)


def exact_spans(text: str, values) -> list[tuple[int, int]]:
    """Find all appearances of bound identifiers, including reused fragments of text."""
    if len(values) > MAX_PROTECTED_VALUES:
        raise GatewayError(422, "too_many_protected_values")
    spans = []
    for raw in values:
        value = validated_value(raw)
        start = text.find(value)
        while start >= 0:
            if len(spans) >= MAX_PROTECTED_SPANS:
                raise GatewayError(422, "too_many_protected_values")
            spans.append((start, start + len(value)))
            start = text.find(value, start + 1)
    return spans
