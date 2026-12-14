"""Versioned structural protection for explicitly labeled opaque identifiers."""

import re
import unicodedata

from maskflow_pack_india.patterns import IFSC_RE

from . import id_formats
from .errors import GatewayError


PACK_VERSIONS = {"common": 7, "india-financial": 7, "healthcare": 7, "employee": 7}
MAX_PROTECTED_VALUES = 256
MAX_PROTECTED_SPANS = 32_768

_LABELS = {
    "taxpayer_id": ("taxpayer id", "taxpayer identification number", "tax identification number", "करदाता पहचान संख्या"),
    "permanent_account_number": ("permanent account number", "pan", "स्थायी खाता संख्या", "पैन नंबर"),
    "bank_account_number": (
        "bank account number", "bank account no", "account number", "बैंक खाता संख्या", "बैंक खाता नंबर", "खाता संख्या",
    ),
    "ifsc_code": ("ifsc code", "ifsc", "आईएफएससी कोड"),
    "lab_record_code": (
        "lab record code", "laboratory record code", "प्रयोगशाला रिकॉर्ड कोड", "लैब रिकॉर्ड कोड", "lab record कोड",
    ),
    "member_id": (
        "member id", "member identification number", "health plan member id", "सदस्य आईडी", "member आईडी",
    ),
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
    "patient_name": ("patient name", "रोगी का नाम", "मरीज का नाम", "मरीज़ का नाम", "patient का नाम"),
    "employee_name": ("employee name", "staff member name", "कर्मचारी का नाम", "स्टाफ सदस्य का नाम", "employee का नाम"),
    "customer_name": ("customer name", "client name", "ग्राहक का नाम", "मुवक्किल का नाम"),
    "account_holder_name": ("account holder name", "खाताधारक का नाम", "खाते के धारक", "account holder का नाम"),
    "account_signatory_name": ("account signatory name", "खाते के हस्ताक्षरकर्ता का नाम"),
    "applicant_name": ("applicant name", "आवेदक का नाम"),
    "beneficiary_name": ("beneficiary name", "लाभार्थी का नाम"),
    "transfer_recipient_name": ("transfer recipient name", "राशि पाने वाला व्यक्ति"),
    "taxpayer_name": ("taxpayer name", "करदाता का नाम"),
    "person_alias": ("person alias", "patient alias", "employee alias", "व्यक्ति का उपनाम", "रोगी का उपनाम"),
    "patient_address": ("patient address", "रोगी का पता", "patient का पता"),
    "employee_address": ("employee address", "कर्मचारी का पता", "employee का पता"),
    "account_holder_address": ("account holder address", "खाताधारक का पता"),
}
_FIELDS = {label: field for field, labels in _LABELS.items() for label in labels}
_SEPARATORS = re.compile(r"[ \t_-]+")
_LABEL = "(?P<label>" + "|".join(
    # Bare finance acronyms are uppercase in prose. Structured keys are case-insensitive.
    rf"(?-i:{name.upper()})" if name in {"pan", "ifsc"} else r"[ \t_-]+".join(map(re.escape, name.split()))
    for name in sorted(_FIELDS, key=len, reverse=True)
) + ")"
_MARKUP = r"(?:\*\*|__|[\"'`”’»])?"
_FIELD_BOUNDARY = r"(?<![\w\u0900-\u097f-])"
_ASCRIPTION = r"(?:(?:is|was)[ \t]+)?(?:listed|recorded|entered|shown)[ \t]+as"
_TRANSFER_ARROW = r"(?:(?:->|→)[ \t]*)?"
_ENGLISH_LOCATION = r"(?:[ \t]+(?:on|in)[ \t]+(?:the|this|that|a|an)(?:[ \t]+[a-z][a-z-]{0,31}){1,5}?)?"
_ENGLISH_VALUE_MARKER = (
    rf"{_ENGLISH_LOCATION}[ \t]+(?:{_ASCRIPTION}|is)(?=[ \t\r\n]|$)[ \t]*{_TRANSFER_ARROW}"
)
_SENTENCE_END = r"(?=[ \t]*(?:[.,;!?।|\r\n]|$))"
_HINDI_VALUE = (r"[ \t]+(?P<value>(?![ \t:=：–—]|\bis\b)[^;!।|\r\n]{1,164}?)[ \t]+"
                rf"(?:(?:दर्ज|लिख[ाीे])[ \t]+)?है{_SENTENCE_END}")


def _field_assignments(*, postposed: bool) -> re.Pattern:
    postposed_value = f"|{_HINDI_VALUE}" if postposed else ""
    return re.compile(
        rf"(?:(?P<table>^[ \t]*\|[ \t]*(?:\*\*|__)?)|{_FIELD_BOUNDARY}){_LABEL}"
        rf"(?(table){_MARKUP}[ \t]*\|[ \t]*|(?:"
        rf"{_MARKUP}{_ENGLISH_LOCATION}[ \t]*[:=：–—][ \t]*(?:\*\*|__)?[ \t]*"
        rf"|(?P<english>{_ENGLISH_VALUE_MARKER}){postposed_value}))",
        re.IGNORECASE | re.MULTILINE,
    )


_FIELD_ASSIGNMENTS = _field_assignments(postposed=False)
_FIELD_ASSIGNMENTS_WITH_POSTPOSED = _field_assignments(postposed=True)
_DIRECT_ACCOUNT = re.compile(
    rf"{_FIELD_BOUNDARY}bank[ \t]+account[ \t]+(?:number|no)[ \t]+"
    rf"(?P<value>[0-9][0-9 \u00a0-]*?)(?:{_SENTENCE_END}|(?=[ \t]+(?:must|should|will|was)[ \t]+))",
    re.IGNORECASE,
)
_ENGLISH_WORD = r"[A-Z][A-Za-z'’-]{1,39}"
_HINDI_WORD = r"[\u0900-\u0963\u0972-\u097f]{2,40}"
_ENGLISH_PERSON = rf"{_ENGLISH_WORD}(?:[ \t]+{_ENGLISH_WORD}){{1,3}}"
_HINDI_PERSON = rf"{_HINDI_WORD}[ \t]+{_HINDI_WORD}"
_ENGLISH_ALIAS_RELATION = re.compile(
    rf"(?:{_FIELD_BOUNDARY}(?P<english>{_ENGLISH_PERSON})"
    rf"|(?:^|[.,;!?।\r\n])[ \t]*(?P<hindi>{_HINDI_PERSON}))"
    r"[ \t]+uses[ \t]+(?:the[ \t]+)?(?:alias|name)(?=[ \t\r\n]|$)[ \t]*",
)
_HINDI_ALIAS_RELATION = re.compile(
    rf"(?:{_FIELD_BOUNDARY}(?P<person>{_ENGLISH_PERSON})[ \t]+|{_FIELD_BOUNDARY})"
    rf"(?:का|उसका|उनका)[ \t]+(?:alias|उपनाम){_HINDI_VALUE}",
)
_ROLE_ASSIGNMENT = re.compile(
    rf"{_FIELD_BOUNDARY}(?:"
    rf"(?:beneficiary|account[ \t]+signatory|applicant|patient)[ \t]+{_ASCRIPTION}"
    r"|(?:patient|client|cardholder|employee)[ \t]+(?:"
    r"uses[ \t]+the[ \t]+name(?![ \t]+(?:field|column|box|attribute|property)s?\b)"
    r"|goes[ \t]+by(?![ \t]+(?:the|a|an)[ \t]+))"
    rf")(?=[ \t\r\n]|$)[ \t]*{_TRANSFER_ARROW}"
    r"|^[ \t]*account[ \t]+signatory[ \t]*\r?\n[ \t]+",
    re.IGNORECASE | re.MULTILINE,
)
_ROLE_NAME = re.compile(
    rf"(?:{_ENGLISH_WORD}(?:[ \t]+{_ENGLISH_WORD}){{0,3}}|{_HINDI_WORD}(?:[ \t]+{_HINDI_WORD}){{0,3}})"
    rf"(?:{_SENTENCE_END}|(?=[ \t]+(?:on[ \t]+(?:this|the)[ \t]+file|when[ \t]+calling)\b))"
)
_HINDI_ROLE_ALIAS = re.compile(
    rf"{_FIELD_BOUNDARY}(?:"
    r"कार्डधारक[ \t]+(?:इस[ \t]+बातचीत[ \t]+में[ \t]+)?"
    rf"(?P<used>{_HINDI_PERSON})[ \t]+नाम[ \t]+इस्तेमाल[ \t]+करते[ \t]+हैं"
    r"|कर्मचारी[ \t]+ने[ \t]+अपना[ \t]+प्रचलित[ \t]+नाम[ \t]+"
    rf"(?P<reported>{_HINDI_PERSON})[ \t]+बताया){_SENTENCE_END}"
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
_END = re.compile(r"[ \t]*(?:[.,;!?।|]|[)\]}](?=[\s.,;!?।|)\]}]|$)|(?=[\r\n]|$))")
# A question mark beside an unquoted identifier can represent an unread digit.
_AMBIGUOUS_ID_END = re.compile(r"[ \t]*\?")
_SERIAL_FIELDS = frozenset({"employee_id", "health_claim_id", "lab_record_code", "medical_record_number",
                           "member_id", "patient_id", "payroll_id"})
_QUOTED_END = re.compile(r"(?=[\s.,;!?।|)\]}]|$)")
_QUOTES = {'"': '"', "'": "'", "`": "`", "“": "”", "‘": "’", "«": "»", "「": "」", "『": "』"}
_UNTYPED_NAME = re.compile(r"[^.,;!?।|\r\n]+")
_QUEUE_LABEL = re.compile(
    r"(?P<label>(?<![\w-])(?:[Ss]tation|[Ww]orksheet|[Qq]ueue|[Cc]laim queue code|[Ss]hift code))"
    r"[ \t]*:?[ \t]+[A-Z0-9][A-Z0-9-]{2,30}"
    r"(?P<boundary>[A-Z]\.[ \t]+(?:Follow|Reconcile|Due|Contents|Review|"
    r"(?:Patient|Employee|Customer|Member)(?=[ \t]+name[ \t]*[:=])))\b"
)
_SERIAL_END = re.compile(r"[0-9](?P<boundary>[A-Z]\.[ \t]+)$")
_OPERATIONAL_HEADER = re.compile(
    r"^[ \t]*(?:(?P<tax>Tax)[ \t]+reconciliation[ \t]*\||(?P<ledger>Ledger)[ \t]+status[ \t]*[:：]"
    r"|(?P<full>Full)[ \t]+name[ \t]*[:=：])",
    re.IGNORECASE | re.MULTILINE,
)

_MONTH_FIELD = re.compile(
    r"(?:^|[.,;।|])[ \t]*(?:(?P<label>(?:[A-Za-z-]+[ \t]+){0,3}month)"
    r"(?:[ \t]*[:=：|][ \t]*|[ \t]+is[ \t]+)"
    r"|(?:the[ \t]+)?(?:renewal|billing|reporting|appointment|filing|coverage|statement)[ \t]+month[ \t]+)"
    r"(?P<month>January|February|March|April|May|June|July|August|September|October|November|December)"
    r"(?=(?:[ \t]+[0-9]{4})?[ \t]*(?:[.,;।|\r\n]|$))",
    re.IGNORECASE | re.MULTILINE,
)
_PRIVATE_CALENDAR = re.compile(
    r"\b(?:birth|born|dob|name|surname|person|patient|employee|member|identity|private|confidential|"
    r"owner|client|customer|borrower|claimant|beneficiary|account[ \t]+holder)\b",
    re.IGNORECASE,
)
_WEEKDAY_SCHEDULE = re.compile(
    r"\b(?:interview|appointment|consultation|check-in|follow-up|meeting|visit)[ \t]+"
    r"(?:(?:is|was|has[ \t]+been)[ \t]+)?(?:moved|rescheduled|postponed|shifted|set)[ \t]+"
    r"(?:to|for|until)[ \t]+(?P<day>Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)"
    rf"{_SENTENCE_END}",
    re.IGNORECASE,
)


def calendar_spans(text: str) -> set[tuple[int, int]]:
    """Return public calendar spans in explicit fields and scheduling clauses."""
    months = {match.span("month") for match in _MONTH_FIELD.finditer(text)
              if not _PRIVATE_CALENDAR.search(match["label"] or "")}
    months.update(match.span("day") for match in _WEEKDAY_SCHEDULE.finditer(text))
    return months


def protected_field(label: str) -> str | None:
    """Identify a known class on a typed JSON or CSV field name."""
    return _FIELDS.get(_SEPARATORS.sub(" ", unicodedata.normalize("NFC", label.strip()).casefold()))


def operational_name_spans(text: str) -> set[tuple[int, int]]:
    """Recognize public header tokens and sentence boundaries after operational codes."""
    spans = set()
    for label in _QUEUE_LABEL.finditer(text):
        spans.add(label.span("boundary"))
        # An apparent initial can also straddle a serial number and the next header.
        serial = _SERIAL_END.search(text, max(0, label.start() - 32), label.start())
        if serial:
            spans.add((serial.start("boundary"), label.end("label")))
    spans.update(header.span(header.lastgroup) for header in _OPERATIONAL_HEADER.finditer(text))
    return spans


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
        if not id_formats.is_bank(value):
            raise GatewayError(422, "unverified_protected_value")
    elif kind == "permanent_account_number":
        if not id_formats.is_pan(value):
            raise GatewayError(422, "unverified_protected_value")
    elif kind == "ifsc_code":
        # A declared IFSC can be masked without relying on a current bank registry.
        if not value.isascii() or not IFSC_RE.fullmatch(value.upper()):
            raise GatewayError(422, "unverified_protected_value")
    elif not (_ID.fullmatch(value) or kind in _SERIAL_FIELDS and id_formats.SERIAL.fullmatch(value)):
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

    postposed = "है" in text
    field_assignments = _FIELD_ASSIGNMENTS_WITH_POSTPOSED if postposed else _FIELD_ASSIGNMENTS
    for label in field_assignments.finditer(text):
        kind = protected_field(label["label"])
        if kind is None:
            raise GatewayError(422, "unverified_protected_value")
        if postposed and label["value"] is not None:
            keep(_postposed_value(label["value"], kind), kind)
        elif label["english"] is None or not _PROCESS_PREDICATE.match(text, label.end()):
            keep(_assigned_value(text, label.end(), kind), kind)
    for role in _ROLE_ASSIGNMENT.finditer(text):
        keep(_role_name(text, role.end()), "person_alias")
    if postposed and ("उपनाम" in text or "alias" in text):
        for relation in _HINDI_ALIAS_RELATION.finditer(text):
            if relation["person"]:
                keep(relation["person"], "person_alias")
            keep(_postposed_value(relation["value"], "person_alias"), "person_alias")
    if "नाम" in text:
        for relation in _HINDI_ROLE_ALIAS.finditer(text):
            keep(relation["used"] or relation["reported"], "person_alias")
    for label in _DIRECT_ACCOUNT.finditer(text):
        if _AMBIGUOUS_ID_END.match(text, label.end("value")):
            raise GatewayError(422, "unverified_protected_value")
        keep(label["value"], "bank_account_number")
    if "uses" in text and ("alias" in text or "name" in text):
        for relation in _ENGLISH_ALIAS_RELATION.finditer(text):
            keep(relation["english"] or relation["hindi"], "person_alias")
            keep(_assigned_value(text, relation.end(), "person_alias"), "person_alias")
    return frozenset(values)


def _role_name(source: str, start: int) -> str:
    """Read a role name with an explicit delimiter or a bounded name shape."""
    opener = source[start:start + 1]
    if closer := _QUOTES.get(opener, "]" if opener == "[" else None):
        return _delimited_value(source, start, closer)
    if match := _ROLE_NAME.match(source, start):
        return match[0]
    raise GatewayError(422, "unverified_protected_value")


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
        return _delimited_value(source, start, closer)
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
    if kind == "bank_account_number":
        match = id_formats.RAW_BANK.match(source, start)
    else:
        match = _RAW_ID.match(source, start)
        formatted = id_formats.PAN if kind == "permanent_account_number" else (
            id_formats.SERIAL if kind in _SERIAL_FIELDS else None
        )
        alternate = formatted.match(source, start) if formatted else None
        if alternate and (match is None or alternate.end() > match.end()):
            match = alternate
    if not match:
        raise GatewayError(422, "unverified_protected_value")
    end = match.end() - int(match[0].endswith("."))
    if not _END.match(source, end) or _AMBIGUOUS_ID_END.match(source, end):
        raise GatewayError(422, "unverified_protected_value")
    return source[start:end]


def _delimited_value(source: str, start: int, closer: str) -> str:
    end = source.find(closer, start + 1)
    if end < 0 or not _QUOTED_END.match(source, end + 1):
        raise GatewayError(422, "unverified_protected_value")
    return source[start + 1:end]


def exact_spans(text: str, values) -> list[tuple[int, int]]:
    """Find all appearances of bound identifiers, including reused fragments of text."""
    if len(values) > MAX_PROTECTED_VALUES:
        raise GatewayError(422, "too_many_protected_values")
    spans = []
    for value in values:
        if not isinstance(value, str) or not (
            _ID.fullmatch(value) or id_formats.is_bank(value) or id_formats.is_pan(value)
            or id_formats.SERIAL.fullmatch(value) or _named_text(value, address=True)
        ):
            raise GatewayError(422, "unverified_protected_value")
        start = text.find(value)
        while start >= 0:
            if len(spans) >= MAX_PROTECTED_SPANS:
                raise GatewayError(422, "too_many_protected_values")
            spans.append((start, start + len(value)))
            start = text.find(value, start + 1)
    seen = set(spans)
    for span in id_formats.alternate_spans(text, values):
        if span not in seen:
            if len(spans) >= MAX_PROTECTED_SPANS:
                raise GatewayError(422, "too_many_protected_values")
            spans.append(span)
            seen.add(span)
    return spans
