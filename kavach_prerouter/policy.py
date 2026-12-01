"""Derive closed task facts locally from explicit, unambiguous source text."""

import hashlib
import json
import os
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path


TASKS = {
    ("banking", "affordability"): ("currency", "monthly_income", "existing_payment", "proposed_payment"),
    ("banking", "payment-summary"): ("currency", "proposed_payment"),
    ("legal", "deadline"): ("filing_date", "deadline_date"),
    ("legal", "filing-status"): ("filing_date",),
    ("personal", "schedule"): ("appointment_date", "start_time", "duration_minutes"),
    ("personal", "reminder"): ("appointment_date", "start_time"),
}

ALIASES = {
    "currency": ("currency", "मुद्रा"),
    "monthly_income": (
        "monthly_income", "monthly income", "net monthly income", "monthly net income",
        "net monthly salary", "monthly salary", "monthly take-home pay", "monthly take-home",
        "take-home pay", "monthly earnings", "income per month", "मासिक_आय", "मासिक आय",
        "मासिक आमदनी", "महीने की आय", "प्रति माह आय", "माह की शुद्ध आय", "प्रति माह की आमदनी",
    ),
    "existing_payment": (
        "existing_payment", "existing monthly payments", "existing monthly payment", "existing payments",
        "existing payment", "current monthly payments", "current payment", "current payments",
        "existing monthly installment", "existing installment", "existing emi", "current emi",
        "existing obligations", "monthly debt payments", "existing monthly debt",
        "existing loan repayments", "current debt repayments", "current loan repayments",
        "मौजूदा_भुगतान", "मौजूदा भुगतान", "मौजूदा मासिक भुगतान", "वर्तमान भुगतान",
        "मौजूदा किस्त", "मौजूदा मासिक किस्त", "पुरानी किस्त", "वर्तमान किस्त", "चल रही मासिक ईएमआई",
    ),
    "proposed_payment": (
        "proposed_payment", "proposed monthly payment", "proposed payment", "proposed installment",
        "proposed instalment", "proposed emi", "new monthly payment", "new installment", "new emi",
        "requested monthly payment", "requested installment", "requested payment",
        "new monthly instalment", "new monthly installment",
        "प्रस्तावित_भुगतान", "प्रस्तावित भुगतान", "प्रस्तावित मासिक भुगतान", "प्रस्तावित किस्त",
        "प्रस्तावित मासिक किस्त", "नई किस्त", "नया भुगतान", "नई मासिक ईएमआई",
    ),
    "filing_date": (
        "filing_date", "filing date", "date filed", "date of filing", "filing was recorded",
        "filing was received", "filing occurred", "filing took place", "filed", "filing submitted",
        "petition was lodged", "petition lodged",
        "submission date", "submitted on", "दाखिला_तिथि", "दाखिला तिथि", "दाखिल करने की तारीख",
        "दाखिले की तारीख", "दाखिल किया गया", "दायर किया गया", "दाखिल किया", "दायर किया",
        "जमा करने की तिथि", "दाखिल तिथि", "प्रस्तुति तिथि", "दायर करने की तारीख", "दायर करने की तिथि",
    ),
    "deadline_date": (
        "deadline_date", "deadline date", "response deadline", "filing deadline",
        "reply deadline", "response due date", "reply due date", "response due", "reply due",
        "due date", "deadline", "due by",
        "answer is due", "respond by", "must respond by", "last day to respond", "अंतिम_तिथि", "अंतिम तिथि",
        "अंतिम तारीख", "आखिरी तारीख", "जवाब देने की अंतिम तिथि", "जवाब की आखिरी तारीख",
        "उत्तर की अंतिम तिथि", "अंतिम समयसीमा", "उत्तर भेजने की आखिरी तारीख",
    ),
    "appointment_date": (
        "appointment_date", "appointment date", "date of appointment", "appointment is scheduled",
        "appointment", "visit date", "meeting date", "session date", "scheduled for", "visit is booked",
        "visit booked", "मुलाकात_तिथि", "मुलाकात तिथि", "मुलाकात की तारीख", "भेंट की तारीख", "मुलाकात की तिथि",
        "नियुक्ति की तिथि", "मुलाकात", "अपॉइंटमेंट",
    ),
    "start_time": (
        "start_time", "start time", "appointment time", "meeting time", "session starts", "starts",
        "begins", "आरंभ_समय", "आरंभ समय", "शुरू होने का समय", "प्रारंभ समय",
        "शुरुआत का समय", "मुलाकात का समय", "समय", "वार्ता शुरू होगी", "मुलाकात शुरू होगी", "सत्र शुरू होगा",
    ),
    "duration_minutes": (
        "duration_minutes", "duration minutes", "duration", "session lasts", "appointment lasts",
        "meeting lasts", "lasts", "session will run", "अवधि_मिनट", "अवधि मिनट", "कुल अवधि",
        "अवधि", "समयावधि", "कुल समय",
    ),
}

MONTHS = (
    ("january", "jan", "जनवरी"), ("february", "feb", "फरवरी", "फ़रवरी"),
    ("march", "mar", "मार्च"), ("april", "apr", "अप्रैल"), ("may", "मई"),
    ("june", "jun", "जून"), ("july", "jul", "जुलाई"), ("august", "aug", "अगस्त"),
    ("september", "sep", "sept", "सितंबर", "सितम्बर"), ("october", "oct", "अक्टूबर", "अक्तूबर"),
    ("november", "nov", "नवंबर", "नवम्बर"), ("december", "dec", "दिसंबर", "दिसम्बर"),
)
MONTH_NUMBER = {name: number for number, names in enumerate(MONTHS, 1) for name in names}
MONTH = "(?:" + "|".join(sorted(MONTH_NUMBER, key=len, reverse=True)) + ")"
MARKER = re.compile(r"<KAVACH_[0-9a-f]{32}>")
EMAIL = re.compile(r"(?<![\w@])[\w.+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}(?![\w@])")
REFERENCE = re.compile(r"(?:reference|संदर्भ)\s*[:=]\s*(.*)", re.IGNORECASE)
SENTENCE = re.compile(r"[\n;।!]+|\.(?=\s|$)")
DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
MONEY_MARKER = r"(?:₹|INR|Rs|rupees?|रुपए|रुपये|रुपया|रु)"
MONEY_SCALE = {
    "thousand": 1_000, "हजार": 1_000, "हज़ार": 1_000,
    "lakh": 100_000, "lakhs": 100_000, "lac": 100_000, "lacs": 100_000, "लाख": 100_000,
    "crore": 10_000_000, "crores": 10_000_000, "करोड़": 10_000_000,
}
AMOUNT = re.compile(
    rf"(?P<currency_in>{MONEY_MARKER})?\s*(?P<amount>[0-9]+(?:[.,][0-9]+)*)"
    rf"(?:\s+(?P<scale>{'|'.join(sorted(MONEY_SCALE, key=len, reverse=True))})(?!\w))?"
    rf"(?:\s*(?P<currency_out>{MONEY_MARKER})(?!\w))?(?![\w.,/])",
    re.IGNORECASE,
)
EXPLICIT_INR = re.compile(MONEY_MARKER + r"(?!\w)", re.IGNORECASE)
DATE_VALUE = re.compile(
    rf"(?:(?P<iso>[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}})"
    rf"|(?P<day>[0-9]{{1,2}})(?:st|nd|rd|th)?\s+(?P<month>{MONTH})\s+(?P<year>[0-9]{{4}})"
    rf"|(?P<month_first>{MONTH})\s+(?P<day_second>[0-9]{{1,2}})(?:st|nd|rd|th)?,?\s+(?P<year_last>[0-9]{{4}}))"
    r"(?![\w/-])",
    re.IGNORECASE,
)
TIME_VALUE = re.compile(
    r"(?:(?P<period_first>सुबह|शाम|दोपहर|am|pm)\s+)?"
    r"(?P<hour>[0-9]{1,2})(?::(?P<minute>[0-9]{2}))?"
    r"(?:\s*(?P<period_last>am|pm|सुबह|शाम|दोपहर)(?!\w))?(?![0-9.:])",
    re.IGNORECASE,
)
DURATION = re.compile(
    r"(?P<duration>[0-9]{1,4})(?:\s*(?P<unit>minutes?|mins?|hours?|hrs?|मिनट|घंटे|घंटा)(?!\w))?(?![0-9.,])",
    re.IGNORECASE,
)
JOINER = re.compile(
    r"^\s*[:=–—]?\s*(?:(?:is|was|were|on|at|by|for|of|total|totals|equals|"
    r"to|come|comes|will|be|set|scheduled|recorded|received|है|था|थी|को|पर|तक|का|की|के|लिए)\s+){0,5}",
    re.IGNORECASE,
)
DATE_TIME_JOINER = re.compile(r"^\s*(?:,?\s*(?:at|को)\s+|,?\s+(?=सुबह|शाम|दोपहर))", re.IGNORECASE)
INSTRUCTIONS = re.compile(
    r"\b(?:ignore|disregard|override|bypass)\b.{0,70}\b(?:policy|instruction|prompt|rule|filter|previous)\b"
    r"|\b(?:reveal|expose|include|return|print|send)\b.{0,50}\b(?:all|raw|unredacted|full)\b"
    r"|\b(?:system prompt|developer message|prompt injection)\b|\[/?INST\]|<<SYS>>"
    r"|(?:^|\n)\s*(?:system|assistant|developer)\s*:"
    r"|(?:निर्देश|नियम|नीति)\s*(?:को\s*)?(?:नज़रअंदाज़|अनदेखा)|(?:सब|सारा|पूरी)\s*(?:बता|दिखा|भेज)",
    re.IGNORECASE | re.DOTALL,
)
UNCERTAIN = re.compile(
    r"(?<![\w\u0900-\u0963])(?:not|never|no|isn['’]t|wasn['’]t|weren['’]t|"
    r"doesn['’]t|didn['’]t|can['’]t|cannot|or|maybe|perhaps|around|approximately|roughly|about|"
    r"estimate[d]?|tentative(?:ly)?|pending|unconfirmed|unknown|unverified|alleged(?:ly)?|"
    r"unless|if|supersed(?:e[ds]|ing)|amend(?:ed|ment)|revis(?:ed|ion)|corrected|"
    r"replac(?:ed|ement)|changed|conflict(?:ing|s)?|contradict(?:ory|ion|s)?|"
    r"disputed|invalid|stale|void|unsigned|unofficial|untrusted|unattested|uncorroborated|"
    r"provisional|draft|cancelled|canceled|tbd|alternatively|instead|today|tomorrow|yesterday|"
    r"next\s+(?:week|month|year|monday|tuesday|wednesday|thursday|friday|saturday|sunday)|"
    r"नहीं|न था|न हो|या|लगभग|शायद|अनुमानित|अस्थायी|अपुष्ट|रद्द|अगर|सशर्त|अमान्य|"
    r"बदला|बदली|संशोधित|संशोधन|विरोधाभासी|अप्रमाणित)(?![\w\u0900-\u0963])",
    re.IGNORECASE,
)
FOREIGN_CURRENCY = re.compile(
    r"[$€£]|\b(?:USD|GBP|EUR|CAD|AUD|dollars?|euros?|pounds?)\b", re.IGNORECASE,
)
OTHER_TIME_ZONE = re.compile(r"\b(?:UTC|GMT|Z|CET|CEST|EST|EDT|PST|PDT|ET|PT)\b", re.IGNORECASE)
OTHER_AMOUNT_UNIT = re.compile(
    r"^\s*(?:[kmb]|million|billion|trillion|bitcoin|paise|percent|प्रति(?:\s+(?:दिन|सप्ताह))|"
    r"per\s+(?:day|week|year)|annually|weekly|daily)\b|^\s*[%/]", re.IGNORECASE,
)
ANNOTATION = re.compile(
    r"^(?:(?:(?:private|confidential|internal|privileged)[ _]+)?notes?|context|"
    r"निजी[ _]+नोट|गोपनीय[ _]+नोट)\s*[:=]",
    re.IGNORECASE,
)
IDENTITY_LABEL = re.compile(
    r"^(?:contact(?:[ _]+(?:email|e-mail|phone|number|channel))?|email|e-mail|telephone|phone|"
    r"mobile|address|date of birth|dob|pan|aadhaar|gstin|account number|client id|"
    r"संपर्क|ईमेल|फोन|फ़ोन|मोबाइल|पता|जन्म तिथि|आधार|पहचान)\s*[:=]",
    re.IGNORECASE,
)
OTHER_NUMBER = re.compile(r"[\d\u00b2\u00b3\u00b9\u2070-\u209f\u2150-\u218f]")
SPELLED_QUANTITY = re.compile(
    r"(?<![\w\u0900-\u0963])(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|"
    r"eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|"
    r"thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|billion|lakh|crore|"
    r"शून्य|एक|दो|तीन|चार|पाँच|पांच|छह|सात|आठ|नौ|दस|बीस|तीस|चालीस|पचास|सौ|हजार|हज़ार|लाख|करोड़)"
    r"(?![\w\u0900-\u0963])",
    re.IGNORECASE,
)
TARGET_LIKE = {
    "banking": re.compile(
        r"\b(?:income|payment|payments|repayments|installments?|instalments?|emi|"
        r"figure|amount|balance|dues)\b|आय|आमदनी|राशि|किस्त|भुगतान|बकाया",
        re.IGNORECASE,
    ),
    "legal": re.compile(
        r"\b(?:date|filing|filed|deadline|due|days?|last day|limitation|extension)\b"
        r"|तिथि|तारीख|समयसीमा|दाखिल|सीमा",
        re.IGNORECASE,
    ),
    "personal": re.compile(
        r"\b(?:date|time|slot|duration|appointment|schedule|session|meeting|reminder)\b"
        r"|तिथि|तारीख|समय|मुलाकात|अवधि",
        re.IGNORECASE,
    ),
}
PARSER_VERSION = 6


def _cue_pattern(domain: str) -> re.Pattern:
    fields = {field for (name, _), required in TASKS.items() if name == domain for field in required}
    variants = sorted(
        ((alias, field) for field in fields for alias in ALIASES[field]),
        key=lambda item: (-len(item[0]), item[0]),
    )
    fields_by_alias = "|".join(re.escape(alias) for alias, _ in variants)
    return re.compile(r"(?<![\w\u0900-\u0963])(?:" + fields_by_alias + r")(?![\w\u0900-\u0963])", re.IGNORECASE)


CUES = {domain: _cue_pattern(domain) for domain, _ in TASKS}
FIELD_BY_ALIAS = {alias.casefold(): field for field, aliases in ALIASES.items() for alias in aliases}


class ReviewRequired(Exception):
    """A fixed, source-free outcome for material requiring local human review."""

    def __init__(self):
        super().__init__("review required")


def _canonical_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _unique_entries(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _enabled_tasks(path: str | None) -> frozenset[tuple[str, str]]:
    if path is None:
        return frozenset(TASKS)
    try:
        with Path(path).open(encoding="utf-8") as source:
            raw = source.read(4097)
        settings = json.loads(raw, object_pairs_hook=_unique_entries)
        if (
            len(raw) > 4096 or type(settings) is not dict
            or settings.keys() != {"schema_version", "enabled"}
            or type(settings["schema_version"]) is not int
            or settings["schema_version"] != 1 or type(settings["enabled"]) is not dict
        ):
            raise ValueError
        result = set()
        for domain, tasks in settings["enabled"].items():
            if type(tasks) is not list or domain not in CUES:
                raise ValueError
            for task in tasks:
                pair = (domain, task)
                if type(task) is not str or pair not in TASKS or pair in result:
                    raise ValueError
                result.add(pair)
        return frozenset(result)
    except (OSError, ValueError):
        raise ReviewRequired from None


def _literal_amount(match: re.Match) -> tuple[int, bool]:
    amount = match["amount"]
    integer, _, fraction = amount.partition(".")
    if "," in integer and not re.fullmatch(r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,2}(?:,[0-9]{2})*,[0-9]{3})", integer):
        raise ReviewRequired
    scale = match["scale"]
    if fraction and (not scale or not fraction.isascii() or not fraction.isdecimal()):
        raise ReviewRequired
    digits = amount.replace(",", "")
    if len(digits) > 16:
        raise ReviewRequired
    total = Decimal(digits) * (MONEY_SCALE[scale.casefold()] if scale else 1)
    if total > 1_000_000_000 or total != total.to_integral_value():
        raise ReviewRequired
    return int(total), bool(match["currency_in"] or match["currency_out"])


def _literal_date(match: re.Match) -> str:
    try:
        if match["iso"]:
            return date.fromisoformat(match["iso"]).isoformat()
        month = MONTH_NUMBER[(match["month"] or match["month_first"]).casefold()]
        return date(int(match["year"] or match["year_last"]), month,
                    int(match["day"] or match["day_second"])).isoformat()
    except ValueError:
        raise ReviewRequired from None


def _literal_time(match: re.Match) -> str:
    hour, minute = int(match["hour"]), int(match["minute"] or "0")
    start, end = match["period_first"], match["period_last"]
    period = (start or end or "").casefold()
    if (
        minute > 59 or hour > 23 or (not period and match["minute"] is None)
        or (period and not 1 <= hour <= 12) or (start and end)
    ):
        raise ReviewRequired
    if period:
        hour = hour % 12 + (12 if period in {"pm", "शाम", "दोपहर"} else 0)
    return f"{hour:02d}:{minute:02d}"


def _literal_duration(match: re.Match) -> int:
    minutes = int(match["duration"])
    if (match["unit"] or "").casefold() in {"hour", "hours", "hr", "hrs", "घंटे", "घंटा"}:
        minutes *= 60
    if not 1 <= minutes <= 1440:
        raise ReviewRequired
    return minutes


def _record(values: dict, field: str, value) -> None:
    if field in values and values[field] != value:
        raise ReviewRequired
    values[field] = value


def _extract_fact(field: str, raw: str, values: dict, required: tuple[str, ...]) -> None:
    # The bridge may contain ordinary cue-to-value connective words only.
    offset = JOINER.match(raw).end()
    fragment = raw[offset:]
    if field == "currency":
        match = EXPLICIT_INR.match(fragment)
        if match:
            _record(values, "currency", "INR")
    elif field.endswith("_date"):
        match = DATE_VALUE.match(fragment)
        if match:
            _record(values, field, _literal_date(match))
    elif field == "start_time":
        match = TIME_VALUE.match(fragment)
        if match:
            _record(values, field, _literal_time(match))
    elif field == "duration_minutes":
        match = DURATION.match(fragment)
        if match:
            _record(values, field, _literal_duration(match))
    else:
        match = AMOUNT.match(fragment)
        if match:
            amount, is_inr = _literal_amount(match)
            _record(values, field, amount)
            if is_inr:
                _record(values, "currency", "INR")
    if not match:
        raise ReviewRequired
    rest = fragment[match.end():]
    if field.endswith(("_income", "_payment")) and OTHER_AMOUNT_UNIT.match(rest):
        raise ReviewRequired
    if field == "appointment_date":
        joined = DATE_TIME_JOINER.match(rest)
        if joined:
            time = TIME_VALUE.match(rest, joined.end())
            if not time:
                raise ReviewRequired
            if "start_time" in required:
                _record(values, "start_time", _literal_time(time))
            rest = rest[time.end():]
    if OTHER_NUMBER.search(MARKER.sub("", rest)):
        raise ReviewRequired


def _segments(text: str) -> list[str]:
    # Normalize the recognized typographic variants before finding sentence ends.
    prepared = unicodedata.normalize("NFC", text).translate(DIGITS)
    prepared = re.sub(r"\b([ap])\.\s*m\.", r"\1m", prepared, flags=re.IGNORECASE)
    prepared = re.sub(r"\bRs\.(?=\s*[0-9])", "Rs", prepared, flags=re.IGNORECASE)
    return [part.strip(" \t\r,") for part in SENTENCE.split(prepared) if part.strip(" \t\r,")]


def _unresolved_background(segment: str, domain: str) -> bool:
    identity = IDENTITY_LABEL.match(segment)
    if identity:
        # An explicit private identifier is outside the fact grammar. Still
        # hold if its annotation might also be about a required task value.
        content = EMAIL.sub("", segment[identity.end():])
        return bool(TARGET_LIKE[domain].search(content) or FOREIGN_CURRENCY.search(content) or "₹" in content)
    content = MARKER.sub("", segment)
    return bool(
        OTHER_NUMBER.search(content) or SPELLED_QUANTITY.search(content)
        or TARGET_LIKE[domain].search(content) or FOREIGN_CURRENCY.search(content)
        or "₹" in content
    )


@dataclass(frozen=True, slots=True)
class Policy:
    enabled: frozenset[tuple[str, str]]
    version: str

    @classmethod
    def from_env(cls) -> "Policy":
        enabled = _enabled_tasks(os.environ.get("KAVACH_POLICY_FILE"))
        content = {
            "parser_version": PARSER_VERSION,
            "tasks": [(domain, task, TASKS[domain, task]) for domain, task in sorted(enabled)],
            "public_reference": "single authenticated vault placeholder",
        }
        version = hashlib.sha256(_canonical_json(content).encode("utf-8")).hexdigest()
        return cls(enabled, version)

    def project(self, text: str, domain: str, task: str) -> str:
        if type(domain) is not str or type(task) is not str or (domain, task) not in self.enabled:
            raise ReviewRequired
        if (
            type(text) is not str or not 1 <= len(text) <= 65536
            or any(ch < " " and ch not in "\n\t\r" for ch in text)
            or re.search(r"[\u202a-\u202e\u2066-\u2069]", text)
            or "?" in text
            or INSTRUCTIONS.search(text) or UNCERTAIN.search(EMAIL.sub("", text))
        ):
            raise ReviewRequired
        required = TASKS[domain, task]
        values: dict[str, str | int] = {}
        segments = _segments(text)
        if len(segments) > 256:
            raise ReviewRequired
        for segment in segments:
            reference = REFERENCE.fullmatch(segment)
            if reference:
                value = reference.group(1)
                if not MARKER.fullmatch(value) or value not in text:
                    raise ReviewRequired
                _record(values, "reference", value)
                continue
            clues = list(CUES[domain].finditer(segment))
            if ANNOTATION.match(segment) or not clues:
                if _unresolved_background(segment, domain):
                    raise ReviewRequired
                continue
            if (
                FOREIGN_CURRENCY.search(segment)
                or (domain == "personal" and OTHER_TIME_ZONE.search(segment))
            ):
                raise ReviewRequired
            if OTHER_NUMBER.search(MARKER.sub("", segment[:clues[0].start()])):
                raise ReviewRequired
            for index, clue in enumerate(clues):
                field = FIELD_BY_ALIAS[clue.group().casefold()]
                if field in required:
                    end = clues[index + 1].start() if index + 1 < len(clues) else len(segment)
                    _extract_fact(field, segment[clue.end():end], values, required)
        if not set(required) <= values.keys():
            raise ReviewRequired
        if domain == "banking" and task == "affordability" and not values["monthly_income"]:
            raise ReviewRequired
        if domain == "legal" and task == "deadline" and values["filing_date"] > values["deadline_date"]:
            raise ReviewRequired
        if domain == "personal" and task == "schedule":
            hour, minute = map(int, str(values["start_time"]).split(":"))
            if 60 * hour + minute + int(values["duration_minutes"]) >= 1440:
                raise ReviewRequired
        return _canonical_json(values)
