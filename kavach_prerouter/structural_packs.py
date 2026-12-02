"""Versioned structural protection for explicitly labeled opaque identifiers."""

import re
import unicodedata

from .errors import GatewayError


PACK_VERSIONS = {"common": 3, "india-financial": 3, "healthcare": 4, "employee": 4}
MAX_PROTECTED_VALUES = 256
MAX_PROTECTED_SPANS = 32_768

_LABELS = {
    "taxpayer_id": ("taxpayer id", "taxpayer identification number", "tax identification number", "करदाता पहचान संख्या"),
    "bank_account_number": ("bank account number", "bank account no", "बैंक खाता संख्या", "बैंक खाता नंबर"),
    "lab_record_code": (
        "lab record code", "laboratory record code", "प्रयोगशाला रिकॉर्ड कोड", "लैब रिकॉर्ड कोड", "lab record कोड",
    ),
    "member_id": ("member id", "member identification number", "सदस्य आईडी", "member आईडी"),
    "patient_id": ("patient id", "patient identification number", "मरीज़ आईडी", "रोगी आईडी", "patient आईडी"),
    "medical_record_number": (
        "medical record number", "mrn", "चिकित्सा रिकॉर्ड संख्या", "मेडिकल रिकॉर्ड नंबर",
        "मेडिकल रिकॉर्ड संख्या", "medical record नंबर",
    ),
    "health_claim_id": ("health insurance claim id", "स्वास्थ्य बीमा दावा आईडी", "health claim आईडी"),
    "employee_id": ("employee id", "employee identification number", "कर्मचारी आईडी",
                    "कर्मचारी पहचान संख्या", "employee आईडी"),
    "payroll_id": ("payroll id", "payroll identification number", "वेतन आईडी", "पेरोल आईडी", "payroll आईडी"),
    "employee_pension_id": ("universal account number", "uan", "यूनिवर्सल अकाउंट नंबर", "uan नंबर"),
    "employee_insurance_id": ("esic insurance number", "ईएसआईसी बीमा संख्या", "esic बीमा नंबर"),
    "patient_name": ("patient name", "रोगी का नाम", "patient का नाम"),
    "employee_name": ("employee name", "कर्मचारी का नाम", "employee का नाम"),
    "account_holder_name": ("account holder name", "खाताधारक का नाम", "account holder का नाम"),
    "taxpayer_name": ("taxpayer name", "करदाता का नाम"),
    "person_alias": ("person alias", "patient alias", "employee alias", "व्यक्ति का उपनाम", "रोगी का उपनाम"),
    "patient_address": ("patient address", "रोगी का पता", "patient का पता"),
    "employee_address": ("employee address", "कर्मचारी का पता", "employee का पता"),
    "account_holder_address": ("account holder address", "खाताधारक का पता"),
}
_FIELDS = {label: field for field, labels in _LABELS.items() for label in labels}
_SEPARATORS = re.compile(r"[ \t_-]+")
_LABEL = "(?P<label>" + "|".join(
    r"[ \t_-]+".join(map(re.escape, name.split())) for name in sorted(_FIELDS, key=len, reverse=True)
) + ")"
_MARKUP = r"(?:\*\*|__|[\"'`”’»])?"
_DECLARATION = re.compile(
    rf"(?:(?P<table>^[ \t]*\|[ \t]*(?:\*\*|__)?)|(?<![\w\u0900-\u097f-]))"
    rf"{_LABEL}{_MARKUP}[ \t]*(?(table)\||[:=：][ \t]*(?:\*\*|__)?)"
    r"[ \t]*",
    re.IGNORECASE | re.MULTILINE,
)
_FIELD_BOUNDARY = r"(?<![\w\u0900-\u097f-])"
_ENGLISH_ASSIGNMENT = re.compile(
    rf"{_FIELD_BOUNDARY}{_LABEL}"
    r"(?:[ \t]+(?:on|in)[ \t]+(?:the|this|that|a|an)(?:[ \t]+[a-z][a-z-]{0,31}){1,5}?)?"
    r"[ \t]+is(?=[ \t\r\n]|$)[ \t]*",
    re.IGNORECASE,
)
_SENTENCE_END = r"(?=[ \t]*(?:[.,;!?।|\r\n]|$))"
_HINDI_VALUE = (r"[ \t]+(?P<value>(?![ \t:=：]|\bis\b)[^;!?।|\r\n]{1,164}?)[ \t]+"
                rf"(?:दर्ज[ \t]+)?है{_SENTENCE_END}")
_HINDI_ASSIGNMENT = re.compile(rf"{_FIELD_BOUNDARY}{_LABEL}{_HINDI_VALUE}", re.IGNORECASE)
_DIRECT_ACCOUNT = re.compile(
    rf"{_FIELD_BOUNDARY}bank[ \t]+account[ \t]+(?:number|no)[ \t]+"
    rf"(?P<value>[0-9][0-9 \t-]*?)(?:{_SENTENCE_END}|(?=[ \t]+(?:must|should|will|was)[ \t]+))",
    re.IGNORECASE,
)
_ENGLISH_PERSON = r"[A-Z][A-Za-z'’-]{1,39}(?:[ \t]+[A-Z][A-Za-z'’-]{1,39}){1,3}"
_HINDI_PERSON = r"[\u0900-\u0963\u0972-\u097f]{2,40}[ \t]+[\u0900-\u0963\u0972-\u097f]{2,40}"
_ENGLISH_ALIAS_RELATION = re.compile(
    rf"(?:{_FIELD_BOUNDARY}(?P<english>{_ENGLISH_PERSON})"
    rf"|(?:^|[.,;!?।\r\n])[ \t]*(?P<hindi>{_HINDI_PERSON}))"
    r"[ \t]+uses[ \t]+(?:the[ \t]+)?(?:alias|name)(?=[ \t\r\n]|$)[ \t]*",
)
_HINDI_ALIAS_RELATION = re.compile(
    rf"(?:{_FIELD_BOUNDARY}(?P<person>{_ENGLISH_PERSON})[ \t]+|{_FIELD_BOUNDARY})"
    rf"(?:का|उसका|उनका)[ \t]+(?:alias|उपनाम){_HINDI_VALUE}",
)
_BARE_ALIAS = re.compile(
    r"[^\W\d_](?:[^\W\d_]|['’-]|[\u0300-\u036f\u0900-\u0963\u0972-\u097f]){1,79}"
    r"(?=[ \t]*(?:[.,;!?।|\r\n]|$)|[ \t]+(?:at|in|on|for|within|during)[ \t]+)"
)
_PROCESS_PREDICATE = re.compile(
    r"(?:a|an|the|required|mandatory|optional|needed|missing|unknown|unavailable|masked|redacted)"
    r"(?=[ \t.,;!?।\r\n]|$)"
)
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{2,46}[A-Za-z0-9]")
_RAW_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]*")
_BANK_ACCOUNT = re.compile(r"[0-9]{9,18}")
_END = re.compile(r"[ \t]*(?:[.,;!?।|]|[)\]}](?=[\s.,;!?।|)\]}]|$)|(?=[\r\n]|$))")
_QUOTED_END = re.compile(r"(?=[\s.,;!?।|)\]}]|$)")
_QUOTES = {'"': '"', "'": "'", "`": "`", "“": "”", "‘": "’", "«": "»", "「": "」", "『": "』"}
_UNTYPED_NAME = re.compile(r"[^.,;!?।|\r\n]+")
_QUEUE_LABEL = re.compile(r"(?<![\w-])(?:[Ss]tation|[Ww]orksheet|[Qq]ueue|[Cc]laim queue code|[Ss]hift code)"
                          r"[ \t]*:?[ \t]+(?P<code>[A-Z0-9][A-Z0-9-]{3,31})"
                          r"\.[ \t]+(?:Follow|Reconcile|Due|Contents|Review)\b")
_OPERATIONAL_INITIAL = re.compile(r"[A-Z]\.[ \t]+(?:Follow|Reconcile|Due|Contents|Review)")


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


def false_person_initials(text: str) -> set[tuple[int, int]]:
    """Recognize a sentence boundary after a labeled uppercase operations code."""
    return {(label.end("code") - 1, label.end()) for label in _QUEUE_LABEL.finditer(text)
            if _OPERATIONAL_INITIAL.fullmatch(text[label.end("code") - 1:label.end()])}


def _named_text(value: str, *, address: bool) -> bool:
    punctuation = "-’' .,/()#" if address else "-’' ."
    return (value.strip() == value and 2 <= len(value) <= (160 if address else 80)
            and any(char.isalpha() for char in value)
            and all(char in punctuation or char.isalpha() or unicodedata.category(char).startswith("M")
                    or address and char.isdecimal() for char in value))


def validated_value(value: object, kind: str = "identifier") -> str:
    """Reject ambiguous declarations rather than masking a possible fragment."""
    if not isinstance(value, str):
        raise GatewayError(422, "unverified_protected_value")
    if kind.endswith(("_name", "_address")) or kind == "person_alias":
        if not _named_text(value, address=kind.endswith("_address")):
            raise GatewayError(422, "unverified_protected_value")
    elif kind == "bank_account_number":
        if not _BANK_ACCOUNT.fullmatch(value):
            raise GatewayError(422, "unverified_protected_value")
    elif not _ID.fullmatch(value):
        raise GatewayError(422, "unverified_protected_value")
    elif kind == "taxpayer_id" and not any(char.isdigit() for char in value):
        raise GatewayError(422, "unverified_protected_value")
    return value


def required_values(text: str) -> frozenset[str]:
    """Discover whole values in explicit assignments and two-column labels."""
    values = set()

    def keep(value, kind):
        values.add(validated_value(value, kind))
        if len(values) > MAX_PROTECTED_VALUES:
            raise GatewayError(422, "too_many_protected_values")

    def field(label):
        kind = protected_field(label["label"])
        if kind is None:
            raise GatewayError(422, "unverified_protected_value")
        return kind

    for label in _DECLARATION.finditer(text):
        kind = field(label)
        keep(_assigned_value(text, label.end(), kind), kind)
    for label in _ENGLISH_ASSIGNMENT.finditer(text):
        if not _PROCESS_PREDICATE.match(text, label.end()):
            kind = field(label)
            keep(_assigned_value(text, label.end(), kind), kind)
    if "है" in text:
        for label in _HINDI_ASSIGNMENT.finditer(text):
            kind = field(label)
            keep(_postposed_value(label["value"], kind), kind)
        if "उपनाम" in text or "alias" in text:
            for relation in _HINDI_ALIAS_RELATION.finditer(text):
                if relation["person"]:
                    keep(relation["person"], "person_alias")
                keep(_postposed_value(relation["value"], "person_alias"), "person_alias")
    for label in _DIRECT_ACCOUNT.finditer(text):
        keep(label["value"], "bank_account_number")
    if "uses" in text and ("alias" in text or "name" in text):
        for relation in _ENGLISH_ALIAS_RELATION.finditer(text):
            keep(relation["english"] or relation["hindi"], "person_alias")
            keep(_assigned_value(text, relation.end(), "person_alias"), "person_alias")
    return frozenset(values)


def _postposed_value(raw, kind):
    value = raw.strip()
    closer = _QUOTES.get(value[:1])
    if closer:
        if len(value) < 2 or value[-1] != closer:
            raise GatewayError(422, "unverified_protected_value")
        return value[1:-1]
    if kind.endswith("_address"):
        raise GatewayError(422, "unverified_protected_value")
    return value


def _assigned_value(source, start, kind):
    closer = _QUOTES.get(source[start:start + 1])
    if closer:
        end = source.find(closer, start + 1)
        if end < 0 or not _QUOTED_END.match(source, end + 1):
            raise GatewayError(422, "unverified_protected_value")
        return source[start + 1:end]
    if kind.endswith("_address"):
        raise GatewayError(422, "unverified_protected_value")
    if kind == "person_alias":
        alias = _BARE_ALIAS.match(source, start)
        if not alias:
            raise GatewayError(422, "unverified_protected_value")
        return alias[0]
    if kind.endswith("_name"):
        match = _UNTYPED_NAME.match(source, start)
        if not match:
            raise GatewayError(422, "unverified_protected_value")
        name = match[0].rstrip()
        words = name.split()
        if not words or source[match.end():match.end() + 1] == "." and len(words[-1]) == 1:
            raise GatewayError(422, "unverified_protected_value")
        return name
    match = _RAW_ID.match(source, start)
    if not match:
        raise GatewayError(422, "unverified_protected_value")
    end = match.end() - int(match[0].endswith("."))
    if not _END.match(source, end):
        raise GatewayError(422, "unverified_protected_value")
    return source[start:end]


def exact_spans(text: str, values) -> list[tuple[int, int]]:
    """Find all appearances of bound identifiers, including reused fragments of text."""
    if len(values) > MAX_PROTECTED_VALUES:
        raise GatewayError(422, "too_many_protected_values")
    spans = []
    for value in values:
        if not isinstance(value, str) or not (_ID.fullmatch(value) or _named_text(value, address=True)):
            raise GatewayError(422, "unverified_protected_value")
        start = text.find(value)
        while start >= 0:
            if len(spans) >= MAX_PROTECTED_SPANS:
                raise GatewayError(422, "too_many_protected_values")
            spans.append((start, start + len(value)))
            start = text.find(value, start + 1)
    return spans
