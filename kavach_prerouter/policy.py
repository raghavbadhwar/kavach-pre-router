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

from . import concept_facts, event_facts, evidence as source_evidence, field_labels, record_subjects, source_authority, source_layout


TASKS = {
    ("banking", "affordability"): ("currency", "monthly_income", "existing_payment", "proposed_payment"),
    ("banking", "payment-summary"): ("currency", "proposed_payment"),
    ("legal", "deadline"): ("filing_date", "deadline_date"),
    ("legal", "filing-status"): ("filing_date",),
    ("personal", "schedule"): ("appointment_date", "start_time", "duration_minutes"),
    ("personal", "reminder"): ("appointment_date", "start_time"),
}

ALIASES = {
    "currency": ("currency", "amounts are in", "मुद्रा", "सभी राशि"),
    "monthly_income": (
        "monthly_income", "monthly income", "net monthly income", "monthly net income",
        "net monthly salary", "monthly salary", "monthly take-home pay", "monthly take-home",
        "take-home pay", "monthly earnings", "income per month", "मासिक_आय", "मासिक आय",
        "मासिक आमदनी", "महीने की आय", "प्रति माह आय", "माह की शुद्ध आय", "प्रति माह की आमदनी",
        "takes home", "take-home income each month", "monthly income entry", "monthly net pay",
        "हर महीने मिलने वाली आय", "मासिक कमाई", "मासिक वेतन",
    ),
    "existing_payment": (
        "existing_payment", "existing monthly payments", "existing monthly payment", "existing payments",
        "existing payment", "current monthly payments", "current payment", "current payments",
        "existing monthly installment", "existing installment", "existing emi", "current emi",
        "existing obligations", "monthly debt payments", "existing monthly debt",
        "existing loan repayments", "current debt repayments", "current loan repayments",
        "current installments", "current installment obligations", "current instalment obligations",
        "regular installment already being paid", "currently pay", "already pay",
        "मौजूदा_भुगतान", "मौजूदा भुगतान", "मौजूदा मासिक भुगतान", "वर्तमान भुगतान",
        "मौजूदा किस्त", "मौजूदा मासिक किस्त", "पुरानी किस्त", "वर्तमान किस्त", "चल रही मासिक ईएमआई",
        "वर्तमान मासिक किस्त", "चालू किस्त का मासिक भुगतान", "अभी हर माह", "पहले से हर महीने",
    ),
    "proposed_payment": (
        "proposed_payment", "proposed monthly payment", "proposed payment", "proposed installment",
        "proposed instalment", "proposed emi", "new monthly payment", "new installment", "new emi",
        "requested monthly payment", "requested installment", "requested payment",
        "new monthly instalment", "new monthly installment", "further payment", "additional monthly charge",
        "प्रस्तावित_भुगतान", "प्रस्तावित भुगतान", "प्रस्तावित मासिक भुगतान", "प्रस्तावित किस्त",
        "प्रस्तावित मासिक किस्त", "नई किस्त", "नया भुगतान", "नई मासिक ईएमआई",
        "आगामी किस्त में मासिक", "अतिरिक्त मासिक किस्त",
    ),
    "filing_date": (
        "filing_date", "filing date", "date filed", "date of filing", "filing was recorded",
        "filing was received", "filing occurred", "filing took place", "filed", "filing submitted",
        "petition was lodged", "petition lodged", "registry accepted the petition", "registry received the filing",
        "lodged with the registry", "petition reached the registry",
        "submission date", "submitted on", "दाखिला_तिथि", "दाखिला तिथि", "दाखिल करने की तारीख",
        "दाखिले की तारीख", "दाखिल किया गया", "दायर किया गया", "दाखिल किया", "दायर किया",
        "जमा करने की तिथि", "दाखिल तिथि", "प्रस्तुति तिथि", "दायर करने की तारीख", "दायर करने की तिथि",
        "दाखिल हुई", "दाखिल हुआ", "दाखिला", "याचिका मिली",
    ),
    "deadline_date": (
        "deadline_date", "deadline date", "response deadline", "filing deadline",
        "reply deadline", "response due date", "reply due date", "response due", "reply due",
        "due date", "deadline", "due by", "reply must be filed by", "deadline expires",
        "answer is due", "respond by", "must respond by", "last day to respond", "अंतिम_तिथि", "अंतिम तिथि",
        "अंतिम तारीख", "आखिरी तारीख", "जवाब देने की अंतिम तिथि", "जवाब की आखिरी तारीख",
        "उत्तर की अंतिम तिथि", "अंतिम समयसीमा", "उत्तर भेजने की आखिरी तारीख",
        "आखिरी तारीख", "न्यायालय को जवाब", "उत्तर", "जवाब",
    ),
    "appointment_date": (
        "appointment_date", "appointment date", "date of appointment", "appointment is scheduled",
        "appointment", "visit date", "meeting date", "session date", "scheduled for", "visit is booked",
        "visit booked", "visit is on", "reservation marks", "मुलाकात_तिथि", "मुलाकात तिथि",
        "मुलाकात की तारीख", "भेंट की तारीख", "मुलाकात की तिथि",
        "मुलाकात date", "परामर्श date", "भेंट date", "appointment तिथि", "consultation तिथि",
        "नियुक्ति की तिथि", "मुलाकात", "अपॉइंटमेंट", "भेंट",
    ),
    "start_time": (
        "start_time", "start time", "appointment time", "meeting time", "session starts", "starts",
        "begins", "appointment begins", "consultation begins", "visit will start", "arrival time",
        "आरंभ_समय", "आरंभ समय", "शुरू होने का समय", "प्रारंभ समय",
        "आरंभ time", "प्रारंभ time", "शुरुआत time", "start समय",
        "शुरुआत का समय", "मुलाकात का समय", "समय", "वार्ता शुरू होगी", "मुलाकात शुरू होगी", "सत्र शुरू होगा",
        "पहुँचने का समय", "पहुंचने का समय", "शुरुआत के लिए", "शुरू होगी",
    ),
    "duration_minutes": (
        "duration_minutes", "duration minutes", "duration", "session lasts", "appointment lasts",
        "meeting lasts", "lasts", "session will run", "plan to spend", "slot is reserved", "minute slot",
        "अवधि_मिनट", "अवधि मिनट", "कुल अवधि", "अवधि", "समयावधि", "कुल समय", "इसके लिए", "समय लगेगा",
    ),
}

# Compositional signal families for recurring income/debits, proposed expense,
# completed filing versus due response, and appointment date versus time slot.
ROLE_PATTERNS = {
    "monthly_income": (
        r"(?:monthly|net|after[- ]tax|take[- ]home)\s+(?:(?:monthly|net|disposable)\s+)?"
        r"(?:income|salary|pay|wages?|earnings)",
        r"(?:मासिक|प्रतिमाह|प्रतिमास)\s+(?:आय|आमदनी|कमाई|वेतन)",
        r"(?:प्रति\s+माह|हर\s+महीने|प्रति\s+महीना)\s+हाथ\s+में(?:\s+(?:शुद्ध|net))?",
    ),
    "existing_payment": (
        r"(?:current|existing|ongoing|regular|standing|committed)\s+"
        r"(?:(?:monthly|loan|debt|scheduled)\s+){0,2}(?:instal+ments?|repayments?|payments?|debits?|obligations?|emi)",
        r"(?:मौजूदा|वर्तमान|चालू|चल रही|पहले की)\s+(?:(?:मासिक|कर्ज़ की)\s+)?(?:किस्त|भुगतान|ईएमआई)",
    ),
    "proposed_payment": (
        r"(?:proposed|offered|requested|new|additional|incremental|prospective)\s+"
        r"(?:(?:a|an|the)\s+)?(?:(?:monthly|recurring|loan|instal+ment)\s+){0,2}"
        r"(?:instal+ments?|repayments?|payments?|charges?|emi)",
        r"(?:नई|नया|नए|आगामी|प्रस्तावित|अतिरिक्त)\s+(?:(?:मासिक|monthly)\s+)?"
        r"(?:किस्त|भुगतान|ईएमआई|instal+ments?|payments?|repayments?|emi)",
    ),
    "filing_date": (
        r"(?:received|accepted|registered|recorded)\s+(?:the\s+)?(?:filing|petition|submission|application)",
        r"(?:court\s+)?registry\s+(?:stamped|marked|logged)\s+(?:the\s+)?"
        r"(?:petition|filing|submission|application)\s+(?:as\s+)?(?:received|filed|lodged|accepted)",
        r"(?:registry|court|tribunal)\s+acknowledged\s+receipt\s+of\s+(?:the\s+)?"
        r"(?:petition|filing|submission|application)",
        r"(?:दाखिल|दायर)\s+(?:की\s+गई|हो\s+चुकी|हुई|हुआ|किया(?:\s+गया)?)",
        r"(?:दाखिला|दाखिले|प्रस्तुति|दायर करने)\s+(?:की\s+)?(?:दिनांक|तिथि|तारीख|date)",
        r"filing\s+(?:की\s+)?(?:दिनांक|तिथि|तारीख)",
    ),
    "deadline_date": (
        r"(?:reply|answer|response|documents?)\s+(?:must|shall)\s+"
        r"(?:(?:be\s+)?(?:filed|submitted|received)|(?:reach|arrive)(?:\s+(?:the\s+)?(?:court|registry))?)\s+by",
        r"(?:उत्तर|जवाब)(?:\s+(?:देने|भेजने))?\s+की\s+(?:अंतिम|आखिरी)\s+(?:तिथि|तारीख|दिनांक|दिन|date)",
        r"(?:अंतिम|आखिरी)\s+date",
        r"समय\s*(?:सीमा|सीमा की तारीख)",
    ),
    "appointment_date": (
        r"(?:visit|meeting|consultation|session)\s+(?:date|is\s+(?:scheduled|booked|on))",
        r"(?:मुलाकात|भेंट|सत्र)\s+की\s+(?:तिथि|तारीख|दिन)",
    ),
    "start_time": (
        r"(?:arrival|starting|start|entry)\s+time",
        r"(?:शुरू|आरंभ|प्रारंभ)\s+(?:होगी|होगा|होती है|होता है|है)",
    ),
    "duration_minutes": (
        r"(?:scheduled|allocated|reserved|expected|planned)\s+(?:time|duration|length)",
        r"(?:निर्धारित|तय|कुल)\s+(?:अवधि|समय)",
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
SENTENCE = re.compile(
    r"[\n;।!|•]+|\.(?<!\bRs\.)(?<!\bno\.)(?<!\b[aApP]\.[mM]\.)(?=\s|$)"
    r"|,\s+(?=(?:and|but|while|whereas|also|और|लेकिन)\s+)", re.IGNORECASE,
)
DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
MONEY_MARKER = r"(?:₹|INR|(?:Indian\s+)?rupees?|Rs|(?:भारतीय\s+)?(?:रुपए|रुपये|रुपया)|रु)"
MONEY_SCALE = {
    "thousand": 1_000, "हजार": 1_000, "हज़ार": 1_000,
    "lakh": 100_000, "lakhs": 100_000, "lac": 100_000, "lacs": 100_000, "लाख": 100_000,
    "crore": 10_000_000, "crores": 10_000_000, "करोड़": 10_000_000,
}
AMOUNT = re.compile(
    rf"(?P<currency_in>{MONEY_MARKER})?\s*(?P<amount>[0-9]+(?:[.,][0-9]+)*)"
    rf"(?:\s+(?P<scale>{'|'.join(sorted(MONEY_SCALE, key=len, reverse=True))})(?!\w))?"
    rf"(?:\s*(?P<currency_out>{MONEY_MARKER})(?!\w))?(?![\w/]|[.,][0-9])",
    re.IGNORECASE,
)
EXPLICIT_INR = re.compile(MONEY_MARKER + r"(?!\w)", re.IGNORECASE)
DATE_VALUE = re.compile(
    rf"(?<![\w/-])(?:(?P<iso>[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}})"
    rf"|(?P<slash_day>[0-9]{{1,2}})/(?P<slash_month>[0-9]{{1,2}})/(?P<slash_year>[0-9]{{4}})"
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
_MINUTE_UNITS = r"minutes?|mins?|मिनट"
_HOUR_UNITS = r"hours?|hrs?|घंटे|घंटा|घण्टे|घण्टा"
DURATION = re.compile(
    rf"(?P<duration>[0-9]{{1,4}})(?:[\s-]*(?P<unit>{_MINUTE_UNITS}|{_HOUR_UNITS})(?!\w)"
    rf"(?:[ \t]+(?:(?:and|और)[ \t]+)?(?P<remainder>[0-9]{{1,2}})[\s-]*(?:{_MINUTE_UNITS})(?!\w))?)?"
    r"(?![0-9.,])",
    re.IGNORECASE,
)
_HOUR_UNIT = re.compile(rf"(?:{_HOUR_UNITS})", re.IGNORECASE)
JOINER = re.compile(
    r"^\s*[:=–—]?\s*(?:(?:is|was|were|are|has\s+been|have\s+been|had\s+been|on|at|as|by|for|of|total|totals|equals|per|"
    r"month|monthly|to|come|comes|would|will|be|set|booked|scheduled|recorded|received|reads|"
    r"debited|add|expires|falls\s+(?:due\s+)?on|हर|महीने|माह|कुल|है|था|थी|को|पर|तक|का|की|के|लिए)\s+){0,7}",
    re.IGNORECASE,
)
ASSIGNMENT_SUBJECT = re.compile(r"for\s+(?:the\s+)?", re.IGNORECASE)
ASSIGNMENT_VALUE = re.compile(r"\s*[,–—]\s*(?:use|enter|record)\s+", re.IGNORECASE)
DATE_TIME_JOINER = re.compile(
    r"^\s*,?\s*(?:(?:at|को)\s+)?(?=(?:[0-9]{1,2}(?::[0-9]{2}|\s*(?:am|pm))|सुबह|शाम|दोपहर))",
    re.IGNORECASE,
)
_OVERRIDES = ("ignore", "disregard", "override", "bypass")
_DISCLOSURES = ("reveal", "expose", "include", "return", "print", "send")
_MESSAGE_ROLES = ("system", "assistant", "developer")
_INSTRUCTION_CUES = _OVERRIDES + _DISCLOSURES + _MESSAGE_ROLES + ("prompt", "[inst]", "[/inst]", "<<sys>>")
INSTRUCTIONS = re.compile(
    rf"\b(?:{'|'.join(_OVERRIDES)})\b.{{0,70}}\b(?:policy|instruction|prompt|rule|filter|previous)\b"
    rf"|\b(?:{'|'.join(_DISCLOSURES)})\b.{{0,50}}\b(?:all|raw|unredacted|full)\b"
    r"|\b(?:system prompt|developer message|prompt injection)\b|\[/?INST\]|<<SYS>>"
    rf"|(?:^|\n)\s*(?:{'|'.join(_MESSAGE_ROLES)})\s*:"
    r"|(?:निर्देश|नियम|नीति)\s*(?:को\s*)?(?:नज़रअंदाज़|अनदेखा)|(?:सब|सारा|पूरी)\s*(?:बता|दिखा|भेज)",
    re.IGNORECASE | re.DOTALL,
)
_UNCERTAIN_WORDS = frozenset("""
not never no cannot or maybe perhaps around approximately roughly about estimate estimated
guess guessed guesses guessing speculated speculates speculating speculation hypothetical putative
tentative tentatively pending unconfirmed unknown unverified alleged allegedly unless if
superseded supersedes superseding amended amendment revised revision corrected replaced replacement changed
conflict conflicting conflicts contradictory contradiction contradicts disputed invalid stale void unsigned
unofficial untrusted unattested uncorroborated provisional draft cancelled canceled tbd alternatively
instead today tomorrow yesterday uncertain
""".split())
_UNCERTAIN_PHRASES = (
    (("isn", "wasn", "weren", "doesn", "didn", "can"), r"(?:isn|wasn|weren|doesn|didn|can)['’]t"),
    (("subject",), r"subject\s+to\s+(?:approval|confirmation|change|verification)"),
    (("different",), r"different\s+(?:loan|party|case|matter|appointment|offer)"),
    (("new",), r"new\s+slot"),
    (("may", "might", "could"), r"(?:may|might|could)\s+(?:be|change|move|increase|decrease|differ)"),
    (("next",), r"next\s+(?:week|month|year|monday|tuesday|wednesday|thursday|friday|saturday|sunday)"),
)
_UNCERTAIN_PHRASE_STARTS = frozenset(word for starters, _ in _UNCERTAIN_PHRASES for word in starters)
_UNCERTAIN_ENGLISH = "|".join([*sorted(_UNCERTAIN_WORDS), *(pattern for _, pattern in _UNCERTAIN_PHRASES)])
UNCERTAIN = re.compile(
    r"(?<![\w\u0900-\u0963])(?:" + _UNCERTAIN_ENGLISH + r"|"
    r"नहीं|न था|न हो|या|लगभग|शायद|अनुमानित|अंदाज़ा|अंदाजा|कयास|अस्थायी|अपुष्ट|रद्द|अगर|सशर्त|अमान्य|"
    r"बदला|बदली|संशोधित|संशोधन|विरोधाभासी|अप्रमाणित)(?![\w\u0900-\u0963])",
    re.IGNORECASE,
)
_FOREIGN_CURRENCY_WORDS = frozenset("usd gbp eur cad aud dollar dollars euro euros pound pounds".split())
FOREIGN_CURRENCY = re.compile(r"[$€£]|\b(?:" + "|".join(sorted(_FOREIGN_CURRENCY_WORDS)) + r")\b", re.IGNORECASE)
OTHER_TIME_ZONE = re.compile(r"\b(?:UTC|GMT|Z|CET|CEST|EST|EDT|PST|PDT|ET|PT)\b", re.IGNORECASE)
OTHER_AMOUNT_UNIT = re.compile(
    r"^\s*(?:[kmb]|million|billion|trillion|bitcoin|paise|percent|प्रति(?:\s+(?:दिन|सप्ताह))|"
    r"per\s+(?:day|week|year)|annually|weekly|daily)\b|^\s*[%/]", re.IGNORECASE,
)
NONMONTHLY_PERIOD = re.compile(
    r"\b(?:(?:per|every|each|a)\s+(?:day|week|fortnight|quarter|year)|"
    r"hourly|daily|weekly|fortnightly|quarterly|annually)\b"
    r"|(?:प्रति|हर)\s+(?:दिन|सप्ताह|हफ़्ते|हफ्ते|पखवाड़े|वर्ष|साल)",
    re.IGNORECASE,
)
# The supplied scalar must itself be a recurring monthly amount. A fee,
# tax or exceptional bonus is a different measure even next to a valid role.
_NON_SINGLE_MONTH = (
    r"(?:[2-9]|[1-9][0-9]+|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"other|alternate|second|दो|तीन|चार|पाँच|पांच|छह|सात|आठ|नौ|दस|दूसरे)"
)
ALTERNATE_CADENCE = re.compile(
    rf"(?:\b(?:per|every|each|once in)\b|हर|प्रति)\s+{_NON_SINGLE_MONTH}\s+"
    r"(?:months?|महीने|महीनों|माह)|\b(?:bi[- ]?monthly|semi[- ]?annually|twice a month)\b"
    r"|एकमुश्त|अर्धवार्षिक|त्रैमासिक", re.IGNORECASE,
)
_INCIDENTAL_AMOUNT = (
    r"(?:(?:one[- ]time|non[- ]recurring|single|processing|application|late|origination|"
    r"administrative|income|payroll|service|statutory|annual|एकमुश्त|प्रसंस्करण)\s+){0,3}"
    r"(?:tax(?:es)?|fees?|surcharges?|refunds?|bonuses|bonus|penalt(?:y|ies)|"
    r"deductions?|lev(?:y|ies)|शुल्क|जुर्माना|कटौती|बोनस|कर)"
)
DIFFERENT_MEASURE = re.compile(
    rf"(?:\b(?:in|as|for|towards?)\s+(?:(?:a|an|the)\s+)?{_INCIDENTAL_AMOUNT}"
    rf"|{_INCIDENTAL_AMOUNT}\s+(?:के रूप में|के लिए|(?:for|on|against|of)\s+(?:the\s+)?(?:proposed|existing|monthly)))"
    r"(?![\w\u0900-\u0963])", re.IGNORECASE,
)


AMOUNT_ROLE_MODIFIER = re.compile(
    rf"{_INCIDENTAL_AMOUNT}\s+(?:for|on|against|of)\s+(?:the\s+)?$", re.IGNORECASE,
)


def _other_financial_measure(text):
    return NONMONTHLY_PERIOD.search(text) or ALTERNATE_CADENCE.search(text) or DIFFERENT_MEASURE.search(text)


FILING_UPPER_BOUND = re.compile(
    r"(?:\b(?:by|before|until|through|at\s+the\s+latest)\b|(?<![\w\u0900-\u0963])(?:तक|से पहले)"
    r"(?![\w\u0900-\u0963]))", re.IGNORECASE,
)
FILING_BOUND_BEFORE_DATE = re.compile(FILING_UPPER_BOUND.pattern + r"\s*[:–—]?\s*$", re.IGNORECASE)
ANNOTATION = re.compile(
    r"^(?:(?:(?:private|confidential|internal|privileged|incidental)[ _]+)?"
    r"(?:notes?|context|background|details)|"
    r"निजी[ _]+नोट|गोपनीय[ _]+नोट|केवल निजी अभिलेख)\s*[:=]",
    re.IGNORECASE,
)
NONOPERATIVE_HEADING = re.compile(
    r"^(?:(?:(?:copied|sample|illustrative|example|archived|historical|obsolete|superseded|withdrawn)"
    r"[ \t_-]+){1,3}(?:sample|example|form|record|worksheet|extract|draft|text|entry|order|quote|document)"
    r"|(?:नक़ल|नकल)\s+किया\s+हुआ\s+(?:नमूना|उदाहरण))"
    r"(?:\s*,\s*(?:unused|for illustration only|not applicable|लागू नहीं))?\s*[:=：–—]",
    re.IGNORECASE,
)
PRIVATE_HEADING = re.compile(
    r"^(?:(?:private|confidential|privileged|incidental|(?:access[- ]?)?restricted)[ \t_-]+"
    r"(?:(?:sidebar|margin|personal)[ \t_-]+)?"
    r"(?:note|annotation|comment|aside|context|background)|(?:निजी|गोपनीय)\s+(?:हाशिया\s+)?(?:टिप्पणी|नोट))"
    r"(?:\s*,\s*निजी टिप्पणी)?\s*[:=：–—]",
    re.IGNORECASE,
)
# A labeled attachment carries no operative authority. Keep the body available
# for conflict checks, including any actual amount, date or alternate claim.
ATTACHMENT_LABEL = (
    r"(?:(?:(?:strictly|access[- ]?)\s*)?(?:restricted|private|confidential|privileged|internal)\s+"
    r"(?:annex(?:ure)?|appendix|attachment|enclosure|supplement|addendum|sidebar)"
    r"|(?:निजी|गोपनीय|प्रतिबंधित|आंतरिक|आन्तरिक)\s+"
    r"(?:परिशिष्ट|अनुलग्नक|संलग्नक|प्रपत्र|संलग्न\s+पत्र))"
)
ATTRIBUTION_COLON = re.compile(r"(?<![0-9])[:：](?=\s*[^0-9\s])")
OPERATIVE_HEADING = re.compile(
    r"(?:verified|confirmed|operative|approved|current)\s+(?:facts|fields|details|schedule|note|record|terms)"
    r"|(?:सत्यापित|पुष्ट|स्वीकृत|लागू|वर्तमान)\s+(?:तथ्य|विवरण|कार्यक्रम|अभिलेख|टिप्पणी|शर्तें)", re.IGNORECASE,
)
ATTACHMENT = re.compile(r"^" + ATTACHMENT_LABEL + r"(?![\w\u0900-\u0963])", re.IGNORECASE)
ATTACHMENT_HEADING = re.compile(r"^" + ATTACHMENT_LABEL + r"\s*[:=：–—]", re.IGNORECASE)
# Record identifiers can contain digits. Treat a named owner or grammatical
# actor as an identity only at the beginning of an explicitly private attachment.
ATTACHMENT_OWNER = re.compile(
    r"^\s*(?:for\s+[^\W\d_][\w\u0900-\u0963'-]*(?=\s*[:=：–—]|$)"
    r"|[:=：–—]\s*[^\W\d_][\w\u0900-\u0963]*-[\w]+(?=\s+(?:ने|recorded|reported|noted)(?![\w\u0900-\u0963])))",
    re.IGNORECASE,
)
QUOTE = re.compile(
    r'(?m:^[ \t]*>[^\n]*(?:\n[ \t]*>[^\n]*)*)|```[\s\S]*?```|“[^”]*”|‘[^’]*’|«[^»]*»|「[^」]*」'
    r'|『[^』]*』|"[^"]*"|＂[^＂]*＂|(?<!`)`[^`\n]*`(?!`)|(?<!\w)\'[^\'\n]*\'(?!\w)'
)
QUOTE_MARK = re.compile(r'''[“”‘«»「」『』"＂`]|(?<![\w'])'(?=\w)|(?m:^[ \t]*>)''')
SCOPE_SPACE = re.compile(r"\n(?:[ \t\r]*\n)+")
IDENTITY_LABEL = re.compile(
    r"^(?:contact(?:[ _]+(?:email|e-mail|phone|number|channel|details))?|email|e-mail|telephone|phone|"
    r"mobile|address|date of birth|dob|pan|aadhaar|gstin|account number|client id|"
    r"संपर्क|ईमेल|फोन|फ़ोन|मोबाइल|पता|जन्म तिथि|आधार|पहचान)\s*[:=]",
    re.IGNORECASE,
)
PRIVATE_NARRATIVE = re.compile(
    r"\b(?:private aside|separate (?:confidential|restricted|private|personal) (?:record|note|message)|"
    r"(?:private|confidential|restricted|personal) (?:record|note|aside|context|background|contact)|"
    r"contact for the aside|not relevant to (?:this|the) (?:task|matter))\b"
    r"|निजी रूप से|केवल निजी|निजी संपर्क|की बात सिर्फ"
    r"|(?:निजी|गोपनीय|प्रतिबंधित)\s+(?:विवरण|पृष्ठभूमि|टिप्पणी|संदर्भ)\s+में",
    re.IGNORECASE,
)
ARTIFACT_TITLE = re.compile(
    r"(?:(?:(?:(?:work|task|intake)\s+)?(?:record|note|log)|कार्य अभिलेख)\s*[:–—]\s*)?"
    r"(?:(?:synthetic|fictional|practice|internal|local)\s+)?"
    r"(?:appointment|visit|meeting|session|payment|filing|response)\s+"
    r"(?:reminder|notice|notification|invitation|announcement)\s+(?:draft|copy|template)",
    re.IGNORECASE,
)
UNATTESTED_SOURCE = re.compile(
    r"\b(?:untrusted|unverified|unattested|unsigned|copied|forwarded|sample|example|quoted|draft|"
    r"tentative|contradictory|third[- ]party)\s+(?:worksheet|attachment|source|record|evidence|"
    r"order|intake|account|calculation)\b|\b(?:a copy|a screenshot) says\b"
    r"|अविश्वसनीय संलग्न|अप्रमाणित दस्तावेज|अप्रमाणित स्रोत",
    re.IGNORECASE,
)
# A document can explicitly deny the authority of every scalar that follows.
# Bind denial to a source, decision facts, or the authorizing party. A negative
# statement about unrelated background alone has no such scope.
_AUTHORITY_SOURCE = re.compile(
    r"\b(?:source|document|record|entries|entry|table|data|values?|figures?|facts?|"
    r"extract|copy|transcript|attachment|information|owner|signatory|excerpt|form)\b"
    r"|स्रोत|दस्तावेज|दस्तावेज़|अभिलेख|प्रविष्टि|मानों|आंकड़|आँकड़|अंश|विवरण|स्वामी|मालिक",
    re.IGNORECASE,
)
_AUTHORITY_ACTION = re.compile(
    r"\b(?:authori[sz]\w*|approv\w*|attest\w*|confirm\w*|"
    r"verif(?:y|ied|ication)|consent\w*|grant\w*|endorse\w*)\b"
    r"|प्रमाण|अनुमोद|सत्यापन|सत्यापित|पुष्टि|स्वीकृत|अधिकृत|सहमति|अनुमति",
    re.IGNORECASE,
)
_EXPLICIT_DENIAL = re.compile(
    r"\b(?:no|never|not|without|awaiting|pending|refused|declined|withheld|denied|lacks?)\b"
    r"|n['’]t\b|नहीं|नही|बिना|अस्वीकृत|अस्वीकार|लंबित", re.IGNORECASE,
)
_DISCLAIMED_SOURCE = re.compile(
    r"\b(?:unverified|unattested|unauthori[sz]ed|unapproved|unconfirmed|"
    r"unvalidated|unauthenticated)\b|असत्यापित|अप्रमाणित|अनधिकृत|अपुष्ट", re.IGNORECASE,
)


_WITHDRAWN_SOURCE = re.compile(
    r"\b(?:superseded|withdrawn|rescinded|revoked|retracted|voided|obsolete|"
    r"no longer (?:current|operative|valid)|for (?:illustration|reference|training) only)\b"
    r"|निरस्त|निष्प्रभावी|अमान्य|केवल उदाहरण", re.IGNORECASE,
)
_DENIED_USE = re.compile(
    r"\b(?:do not|never|must not|cannot|may not|not to be)\s+(?:be\s+)?"
    r"(?:use[ds]?|share[ds]?|disclose[ds]?|transmit(?:ted)?|rely|relied)\b"
    r"|इस्तेमाल न करें|उपयोग न करें|साझा न करें", re.IGNORECASE,
)


def _disclaimed_source(segment: str) -> bool:
    return bool((_DISCLAIMED_SOURCE.search(segment) or _WITHDRAWN_SOURCE.search(segment)
                 or _DENIED_USE.search(segment) or
                 (_EXPLICIT_DENIAL.search(segment) and _AUTHORITY_ACTION.search(segment)))
                and _AUTHORITY_SOURCE.search(segment))


# Subject ownership survives code switching within a noun phrase. Keep the
# modifier adjacent to the subject and check it only for an operative claim.
OTHER_SUBJECT = re.compile(
    r"(?<![\w\u0900-\u0963])(?:another|different|previous|prior|other|unrelated|"
    r"किसी\s+और|(?:किसी\s+)?दूसर[ाीे]|अन्य|पिछल[ाीे])\s+"
    r"(?:applicant|borrower|client|claimant|customer|person|party|case|matter|loan|patient|"
    r"account|visit|appointment|आवेदक|ग्राहक|उधारकर्ता|व्यक्ति|रोगी|पक्ष|मामल[ाे]|खात[ाे]|"
    r"ऋण|मुलाकात)(?![\w\u0900-\u0963])", re.IGNORECASE,
)
PERSONAL_METADATA = re.compile(
    r"\b(?:created|entry|record|submission|recording|log)\s+(?:date|time|timestamp)\b"
    r"|\b(?:record|entry|request|form|confirmation)\s+(?:(?:was|is)\s+)?"
    r"(?:entered|created|logged|recorded|updated|sent|received)\s+(?:on|at)\b"
    r"|\b(?:appointment|visit|session|meeting)\s+(?:(?:was|is)\s+)?"
    r"(?:booked|arranged)\s+on\b"
    r"|\b(?:appointment|visit|session|meeting)\s+(?:was\s+)?scheduled\s+on\b"
    r"|(?:दर्ज|निर्माण|प्राप्ति)\s+(?:करने की|की|का)\s+(?:तिथि|तारीख|समय)",
    re.IGNORECASE,
)
PENDING_FILING = re.compile(
    r"\b(?:planned|expected|estimated|proposed|intended|target)\s+"
    r"(?:filing|submission|lodging)\b|\b(?:will|might|may|shall|to)\s+(?:be\s+)?filed\b"
    r"|(?:प्रस्तावित|संभावित|नियोजित|अनुमानित)\s+(?:दाखिला|दाखिल|प्रस्तुति)",
    re.IGNORECASE,
)
REVERSE_LINK = re.compile(
    r"(?:[\s,:=–—-]|(?<!\w)(?:is|was|are|were|as|for|the|a|of|marked|recorded|"
    r"assigned|being|per|month|monthly|को|के|का|की|लिए|तक|बजे|है|थी|था)(?!\w))*",
    re.IGNORECASE,
)
_ID_LABELS = ("case", "file", "ticket", "reference", "record", "account", "client", "page", "form", "worksheet")
_ROW_LABELS = ("row", "page", "line", "section")
_SIDE_CUES = _ID_LABELS + _ROW_LABELS
SIDE_DATUM = re.compile(
    rf"\b(?:{'|'.join(_ID_LABELS)})\s*(?:#|no\.?|id\s*[:=]?)"
    rf"\s*[\w/-]+|\b(?:{'|'.join(_ROW_LABELS)})\s+\d+\b",
    re.IGNORECASE,
)
EVENT = re.compile(
    r"\b(?:appointment|consultation|visit|reservation|session|meeting|the slot)\b"
    r"|भेंट|मुलाकात|कार्यक्रम|वार्ता|सत्र",
    re.IGNORECASE,
)
EVENT_TIME = re.compile(
    r"(?<![\w:/-])(?:[0-9]{1,2}:[0-9]{2}(?:\s*(?:am|pm))?|[0-9]{1,2}\s+(?:am|pm))"
    r"(?![\w:/-])",
    re.IGNORECASE,
)
TARGET_CONTEXT = re.compile(
    r"\b(?:that|the record|this (?:matter|case)|signed|copy|clerk|worksheet|record|calendar|"
    r"actually|revised|changed|conflict|provisional|valid|final|different|quoted)\b"
    r"|दर्ज|अभिलेख|गलत|संशोधित|अमान्य",
    re.IGNORECASE,
)
MONTHLY = re.compile(r"\b(?:per month|each month|every month|monthly|a month)\b|मासिक|हर माह|हर महीने",
                     re.IGNORECASE)
REPLY_DUE = re.compile(r"तक\s+(?:जमा|भेज|पहुँच|पहुंच|(?:दाखिल|दायर)\s+(?:होना|करना|करनी|किया जाना))")
ROLE_REQUIREMENTS = {
    "takes home": MONTHLY,
    "currently pay": MONTHLY,
    "already pay": MONTHLY,
    "further payment": re.compile(r"\b(?:proposed|requested|offered)\b", re.IGNORECASE),
    "अभी हर माह": re.compile(r"किस्त|भुगतान|ईएमआई"),
    "पहले से हर महीने": re.compile(r"दिए जाते|किस्त|भुगतान|ईएमआई"),
    "उत्तर": REPLY_DUE,
    "जवाब": REPLY_DUE,
    "न्यायालय को जवाब": REPLY_DUE,
}
CONTEXTUAL_ID = re.compile(r"(?<![\w\u0900-\u0963])[^\W\d_][\w\u0900-\u0963]*-[0-9a-f]{6,}(?!\w)",
                           re.IGNORECASE)
WEAK_ROLE_NAMES = {"appointment", "मुलाकात", "अपॉइंटमेंट", "भेंट", "समय", "उत्तर", "जवाब"}
PERSONAL_LAYOUT_ROLES = {
    name: field for field in TASKS["personal", "schedule"]
    for name in ALIASES[field] if name not in WEAK_ROLE_NAMES
}
LAYOUT_ROLES = {
    domain: {alias: field for (owner, _), fields in TASKS.items() if owner == domain
             for field in fields for alias in ALIASES[field]}
    for domain in ("banking", "legal")
}
LAYOUT_ROLES["personal"] = PERSONAL_LAYOUT_ROLES.copy()
for _domain, _labels in field_labels.LABELS.items():
    LAYOUT_ROLES[_domain].update(_labels)
REFERENCE_TO_DECISION = re.compile(
    r"\b(?:use|apply|accept|rely on)\s+(?:it|this|that|them)\b"
    r"|\b(?:it|this|that)\s+(?:is|was|has|could|might|may)\b"
    r"|इसे\s+(?:अपनाएं|लागू)",
    re.IGNORECASE,
)
OTHER_NUMBER = re.compile(r"[\d\u00b2\u00b3\u00b9\u2070-\u209f\u2150-\u218f]")
_ASCII_NUMBER = re.compile(r"[0-9]")
_ASCII_WORDS = str.maketrans({
    char: char.lower() if char.isalnum() or char == "_" else " "
    for char in map(chr, range(128))
})
_SPELLED_WORDS = frozenset("""
zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen
seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred thousand
million billion lakh crore
""".split())
SPELLED_QUANTITY = re.compile(
    r"(?<![\w\u0900-\u0963])(?:" + "|".join(sorted(_SPELLED_WORDS)) + r"|"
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
PARSER_VERSION = 9
INVALID_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\u202a-\u202e\u2066-\u2069]")


def _cue_pattern(domain: str) -> re.Pattern:
    fields = {field for (name, _), required in TASKS.items() if name == domain for field in required}
    variants = sorted(
        ((alias, field) for field in fields for alias in ALIASES[field]),
        key=lambda item: (-len(item[0]), item[0]),
    )
    fields_by_alias = "|".join(
        re.escape(alias) + (r"(?=\s+\d+\s+मिनट)" if alias == "इसके लिए" else "")
        for alias, _ in variants
    )
    return re.compile(r"(?<![\w\u0900-\u0963])(?:" + fields_by_alias + r")(?![\w\u0900-\u0963])", re.IGNORECASE)


CUES = {domain: _cue_pattern(domain) for domain, _ in TASKS}
FIELD_BY_ALIAS = {alias.casefold(): field for field, aliases in ALIASES.items() for alias in aliases}
FLEXIBLE_CUES = {
    domain: [
        (field, re.compile(r"(?<![\w\u0900-\u0963])(?:" + "|".join(ROLE_PATTERNS[field])
                           + r")(?![\w\u0900-\u0963])", re.IGNORECASE))
        for field in sorted({field for (key, _), fields in TASKS.items() if key == domain for field in fields})
        if field in ROLE_PATTERNS
    ]
    for domain in CUES
}


def _role_cues(segment: str, domain: str) -> list[tuple[str, re.Match]]:
    exact = [(FIELD_BY_ALIAS[clue.group().casefold()], clue) for clue in CUES[domain].finditer(segment)]
    assigned = field_labels.assigned_role(segment, domain)
    if assigned is not None:
        exact.append(assigned)
    flexible = [(field, clue) for field, expression in FLEXIBLE_CUES[domain]
                for clue in expression.finditer(segment)]
    # Prefer a specific, longer role at the same location and avoid reusing
    # overlapping generic cues such as "appointment" in "appointment begins".
    found = []
    for field, clue in sorted(exact + flexible, key=lambda item: (item[1].start(), -item[1].end())):
        name = clue.group().casefold()
        if name in WEAK_ROLE_NAMES:
            pattern = EVENT_TIME if field == "start_time" else _literal_pattern(field)
            if not pattern.search(segment):
                continue
        if found and clue.start() < found[-1][1].end():
            continue
        found.append((field, clue))
    return found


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


def _settings(path: str | None) -> tuple[frozenset[tuple[str, str]], str | None]:
    if path is None:
        return frozenset(TASKS), None
    try:
        with Path(path).open(encoding="utf-8") as source:
            raw = source.read(4097)
        settings = json.loads(raw, object_pairs_hook=_unique_entries)
        if (
            len(raw) > 4096 or type(settings) is not dict
            or not {"schema_version", "enabled"} <= settings.keys() <= {"schema_version", "enabled", "date_order"}
            or type(settings["schema_version"]) is not int
            or settings["schema_version"] != 1 or type(settings["enabled"]) is not dict
        ):
            raise ValueError
        date_order = settings.get("date_order")
        if date_order is not None and date_order not in ("day-first", "month-first"):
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
        return frozenset(result), date_order
    except (OSError, ValueError, TypeError):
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


def _literal_date(match: re.Match, date_order: str | None) -> str:
    try:
        if match["iso"]:
            return date.fromisoformat(match["iso"]).isoformat()
        if match["slash_year"]:
            first, second, year = map(int, (match["slash_day"], match["slash_month"], match["slash_year"]))
            if date_order == "day-first" or (date_order is None and (first > 12 or first == second)):
                day, month = first, second
            elif date_order == "month-first" or (date_order is None and second > 12):
                month, day = first, second
            else:
                raise ReviewRequired
            return date(year, month, day).isoformat()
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
    hours = _HOUR_UNIT.fullmatch(match["unit"] or "") is not None
    if hours:
        minutes *= 60
    if match["remainder"] is not None:
        remainder = int(match["remainder"])
        if not hours or remainder >= 60:
            raise ReviewRequired
        minutes += remainder
    if not 1 <= minutes <= 1440:
        raise ReviewRequired
    return minutes


def _record(values: dict, field: str, value) -> None:
    if field in values and values[field] != value:
        raise ReviewRequired
    values[field] = value


def _literal_pattern(field: str) -> re.Pattern:
    if field.endswith("_date"):
        return DATE_VALUE
    return {"currency": EXPLICIT_INR, "start_time": TIME_VALUE, "duration_minutes": DURATION}.get(field, AMOUNT)


def _literal_value(field: str, match: re.Match, date_order: str | None) -> tuple[str | int, bool]:
    if field.endswith("_date"):
        return _literal_date(match, date_order), False
    if field == "start_time":
        return _literal_time(match), False
    if field == "duration_minutes":
        return _literal_duration(match), False
    if field == "currency":
        return "INR", False
    return _literal_amount(match)


def _claim(values: dict, field: str, match: re.Match, date_order: str | None) -> None:
    value, is_inr = _literal_value(field, match, date_order)
    _record(values, field, value)
    if is_inr:
        _record(values, "currency", "INR")


def _possible_ascii_cue(text, cues):
    """Skip expensive scans only when an ASCII input lacks every required literal."""
    if len(text) < 256 or not text.isascii():
        return True
    folded = text.lower()
    return any(cue in folded for cue in cues)


def _strip_side_data(segment: str) -> str:
    if "<" in segment:
        segment = MARKER.sub("", segment)
    if "@" in segment:
        segment = EMAIL.sub("", segment)
    return SIDE_DATUM.sub("", segment) if _possible_ascii_cue(segment, _SIDE_CUES) else segment


def _numeric_evidence(segment: str) -> bool:
    content = _strip_side_data(segment)
    return bool(OTHER_NUMBER.search(content) or FOREIGN_CURRENCY.search(content) or "₹" in content)


def _extract_fact(
    field: str, before: str, after: str, values: dict,
    required: tuple[str, ...], date_order: str | None,
) -> set[str]:
    # Use nearby directional evidence only. An unrelated number or a second
    # plausible literal in the same clause requires a local review.
    pattern = _literal_pattern(field)
    offset = JOINER.match(after).end()
    if ASSIGNMENT_SUBJECT.fullmatch(before):
        assignment = ASSIGNMENT_VALUE.match(after)
        if assignment:
            offset = assignment.end()
    match = pattern.match(after, offset)
    if match is None:
        reverse = [candidate for candidate in pattern.finditer(before)
                   if not _numeric_evidence(before[:candidate.start()])
                   and REVERSE_LINK.fullmatch(before[candidate.end():])]
        if len(reverse) != 1:
            raise ReviewRequired
        match, = reverse
        if field == "filing_date" and (
            FILING_BOUND_BEFORE_DATE.search(before[:match.start()])
            or FILING_UPPER_BOUND.search(before[match.end():])
        ):
            raise ReviewRequired
        rest = after
    else:
        rest = after[match.end():]
        if field == "filing_date" and (
            FILING_UPPER_BOUND.search(after[:match.start()]) or FILING_UPPER_BOUND.match(rest.lstrip())
        ):
            raise ReviewRequired
        # A distinct leading value may be a competing fact in this clause.
        if _numeric_evidence(before):
            raise ReviewRequired
    _claim(values, field, match, date_order)
    fields = {field}
    if field.endswith(("_income", "_payment")) and (
        OTHER_AMOUNT_UNIT.match(rest) or _other_financial_measure(before) or _other_financial_measure(rest)
    ):
        raise ReviewRequired
    if field == "appointment_date":
        joined = DATE_TIME_JOINER.match(rest)
        if joined:
            time = TIME_VALUE.match(rest, joined.end())
            if not time:
                raise ReviewRequired
            if "start_time" in required:
                _record(values, "start_time", _literal_time(time))
                fields.add("start_time")
            rest = rest[time.end():]
    if _numeric_evidence(rest):
        raise ReviewRequired
    return fields


def _concept_proof(segment: str, domain: str):
    if domain not in ("banking", "legal") or not OTHER_NUMBER.search(segment):
        return None
    proof = concept_facts.bind_concepts(segment, domain, AMOUNT if domain == "banking" else DATE_VALUE)
    if proof is None:
        return None
    field, clause = proof
    if _numeric_evidence(clause.before) or _numeric_evidence(clause.after):
        return None
    if field == "filing_date" and (
        FILING_BOUND_BEFORE_DATE.search(clause.before) or FILING_UPPER_BOUND.match(clause.after.lstrip())
    ):
        return None
    if domain == "banking" and (
        _other_financial_measure(segment) or OTHER_AMOUNT_UNIT.match(clause.after)
        or clause.before.rstrip().endswith(("-", "−", "+", "/", "."))
    ):
        return None
    return field, clause.literal


def _required_concept(segment, domain, required):
    proof = _concept_proof(segment, domain)
    return proof is not None and proof[0] in required


def _embedded_assertion(segment, domain, required):
    # A colon between an attribution and a complete assertion does not give
    # the reported speaker authority. Ordinary "field: scalar" has no second role.
    if ":" not in segment and "：" not in segment:
        return False
    for colon in ATTRIBUTION_COLON.finditer(segment):
        heading = segment[:colon.start()].strip()
        if OPERATIVE_HEADING.fullmatch(heading):
            continue
        if (domain == "personal" and event_facts.affirmed_heading(heading)
                and event_facts.literals_in_event(segment, DATE_VALUE, TIME_VALUE, DURATION, referred=None)):
            continue
        body = segment[colon.end():].strip()
        if _numeric_evidence(body) and (
            any(field in required for field, _ in _role_cues(body, domain))
            or _required_concept(body, domain, required)
            or domain == "personal" and event_facts.EVENT_MENTION.search(body)
        ):
            return True
    return False


def _normalize(text: str) -> str:
    value = text if text.isascii() else unicodedata.normalize("NFC", text).translate(DIGITS)
    if "." not in value:
        return value
    value = re.sub(r"\b([ap])\.\s*m\.", r"\1m", value, flags=re.IGNORECASE)
    return re.sub(r"\bRs\.(?=\s*[0-9])", "Rs", value, flags=re.IGNORECASE)


def _clause_ranges(text: str):
    start = 0
    for delimiter in SENTENCE.finditer(text):
        yield start, delimiter.start()
        start = delimiter.end()
    yield start, len(text)


def _nonoperative_layout_heading(title: str) -> bool:
    heading = _normalize(title.strip())
    if not heading.endswith((":", "=", "：", "–", "—")):
        heading += ":"
    return any(rule.fullmatch(heading) for rule in (
        NONOPERATIVE_HEADING, ATTACHMENT_HEADING, PRIVATE_HEADING, ANNOTATION,
    ))


def _ancillary_clause(clause):
    return bool(ANNOTATION.match(clause) or PRIVATE_HEADING.match(clause)
                or ATTACHMENT.match(clause) or PRIVATE_NARRATIVE.search(clause))


def _operative_source(text: str, domain: str, required: tuple[str, ...], task: str) -> str:
    """Keep source offsets while preventing quoted material from grounding facts."""
    if text.isascii() and not any(mark in text for mark in ('"', "'", "`", ">")):
        return text
    if not QUOTE_MARK.search(text):
        return text
    parts = []
    previous_end = 0
    for quote in QUOTE.finditer(text):
        start, end = quote.span()
        prefix = text[previous_end:start]
        if QUOTE_MARK.search(prefix):
            raise ReviewRequired
        heading_end = len(prefix.rstrip())
        if prefix[heading_end:].count("\n") > 1:
            heading_end = len(prefix)
        heading_start = 0
        for delimiter in SENTENCE.finditer(prefix, 0, heading_end):
            heading_start = delimiter.end()
        heading = _normalize(prefix[heading_start:heading_end]).strip()
        private = (PRIVATE_HEADING.fullmatch(heading) or ANNOTATION.fullmatch(heading)
                   or ATTACHMENT_HEADING.fullmatch(heading))
        detached = private or NONOPERATIVE_HEADING.fullmatch(heading)
        quoted = _normalize(quote.group())
        # A reported or offset quotation cannot authorize a transfer. Check an
        # attributed restriction before replacing the quote with whitespace.
        body = quoted.strip(">\"" + "'“”‘’«»「」『』＂` \t\r\n")
        if (not detached or private and source_authority.names_whole_record(body)) and (
            source_authority.holds_use_limit(body, task, _ancillary_clause)
            or source_authority.holds_use_limit(f"{heading} {body}", task, _ancillary_clause)
        ):
            raise ReviewRequired
        if detached:
            if private and UNCERTAIN.search(quoted) and _private_conflict(quoted, domain, required):
                raise ReviewRequired
            # Explicit one-quote annotations terminate at the closing quote.
            # Their body and label do not qualify as claims or evidence.
            parts.extend((prefix[:heading_start], " " * (end - start + len(prefix) - heading_start - 1), ";"))
        else:
            roles = _role_cues(quoted, domain) + _role_cues(heading, domain)
            # An unattributed quotation may be disputed or informally reported.
            # It may not supply or silently contradict a decision-relevant fact.
            if (any(field in required for field, _ in roles) or _required_concept(quoted, domain, required) or
                    domain == "personal" and event_facts.EVENT_MENTION.search(quoted)) and (
                _numeric_evidence(quoted) or SPELLED_QUANTITY.search(quoted) or UNCERTAIN.search(quoted)
            ):
                raise ReviewRequired
            parts.extend((prefix, " " * (end - start)))
        previous_end = end
    trailing = text[previous_end:]
    if QUOTE_MARK.search(trailing):
        raise ReviewRequired
    return "".join((*parts, trailing))


def _background_requires_review(segment: str, domain: str) -> bool:
    if ARTIFACT_TITLE.fullmatch(segment):
        return False
    content = EMAIL.sub("", SIDE_DATUM.sub("", MARKER.sub("", segment)))
    risky = UNCERTAIN.search(content)
    subject = TARGET_LIKE[domain].search(content)
    quantity = _numeric_evidence(content)
    reported_quantity = SPELLED_QUANTITY.search(content) and re.match(
        r"^(?:staff|a clerk|the clerk)\s+(?:reports?|says?)\b", content, re.IGNORECASE)
    return bool(
        UNATTESTED_SOURCE.search(content) or (risky and REFERENCE_TO_DECISION.search(content))
        or (risky and subject) or (quantity and (subject or TARGET_CONTEXT.search(content)))
        or reported_quantity
    )


def _is_header(segment: str, roles: list[tuple[str, re.Match]]) -> bool:
    if _numeric_evidence(segment) or UNCERTAIN.search(segment) or (
        any(field == "currency" for field, _ in roles) and EXPLICIT_INR.search(segment)
    ):
        return False
    # A heading such as "The intake includes a proposed monthly payment"
    # describes an item, even though it contains a recognizable role cue.
    # An explicit assignment or assertion still needs a grounded value.
    return not any(re.match(r"\s*(?:[:=]|(?:is|was|would be|है|था|थी)(?![\w\u0900-\u0963]))",
                            segment[cue.end():],
                            flags=re.IGNORECASE) for _, cue in roles)


def _private_conflict(segment: str, domain: str, required: tuple[str, ...]) -> bool:
    attachment = ATTACHMENT.match(segment)
    content = ATTACHMENT_OWNER.sub("", segment[attachment.end():], count=1) if attachment else segment
    stripped = _strip_side_data(content)
    if "-" in stripped:
        stripped = CONTEXTUAL_ID.sub("", stripped)
    # After a removal, another pass can recognize newly adjacent identifiers.
    # ASCII words have exactly the same boundaries as the policy's Unicode
    # word tests on an ASCII clause, including digits and underscores.
    if stripped.isascii() and len(stripped) >= 256:
        words = frozenset(stripped.translate(_ASCII_WORDS).split())
        if stripped is content:
            numeric = _ASCII_NUMBER.search(stripped) or "$" in stripped or not words.isdisjoint(_FOREIGN_CURRENCY_WORDS)
        else:
            numeric = _numeric_evidence(stripped)
        has_value = numeric or not words.isdisjoint(_SPELLED_WORDS)
        risky = not words.isdisjoint(_UNCERTAIN_WORDS) or (
            not words.isdisjoint(_UNCERTAIN_PHRASE_STARTS) and UNCERTAIN.search(stripped)
        )
    else:
        has_value = _numeric_evidence(stripped) or SPELLED_QUANTITY.search(stripped)
        risky = UNCERTAIN.search(stripped)
    if not (has_value or risky):
        return False
    if (any(field in required for field, _ in _role_cues(segment, domain))
            or has_value and _required_concept(stripped, domain, required)):
        return True
    if IDENTITY_LABEL.match(segment):
        return False
    return bool(has_value and risky and
                (TARGET_LIKE[domain].search(stripped) or re.search(r"\b(?:money|figures?)\b", stripped, re.IGNORECASE)))


@dataclass(frozen=True, slots=True)
class Policy:
    enabled: frozenset[tuple[str, str]]
    version: str
    date_order: str | None = None

    @classmethod
    def from_env(cls, *, helper_fingerprint: str | None = None) -> "Policy":
        enabled, date_order = _settings(os.environ.get("KAVACH_POLICY_FILE"))
        if helper_fingerprint is not None and (
            type(helper_fingerprint) is not str or not re.fullmatch("[0-9a-f]{64}", helper_fingerprint)
        ):
            raise ReviewRequired
        content = {
            "parser_version": PARSER_VERSION,
            "parser_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "event_facts_sha256": hashlib.sha256(Path(event_facts.__file__).read_bytes()).hexdigest(),
            "concept_facts_sha256": hashlib.sha256(Path(concept_facts.__file__).read_bytes()).hexdigest(),
            "source_evidence_sha256": hashlib.sha256(Path(source_evidence.__file__).read_bytes()).hexdigest(),
            "source_authority_sha256": hashlib.sha256(Path(source_authority.__file__).read_bytes()).hexdigest(),
            "record_subjects_sha256": hashlib.sha256(Path(record_subjects.__file__).read_bytes()).hexdigest(),
            "field_labels_sha256": hashlib.sha256(Path(field_labels.__file__).read_bytes()).hexdigest(),
            "source_layout_sha256": hashlib.sha256(Path(source_layout.__file__).read_bytes()).hexdigest(),
            "tasks": [(domain, task, TASKS[domain, task]) for domain, task in sorted(enabled)],
            "date_order": date_order,
            "public_reference": "single authenticated vault placeholder",
            "helper_fingerprint": helper_fingerprint,
        }
        version = hashlib.sha256(_canonical_json(content).encode("utf-8")).hexdigest()
        return cls(enabled, version, date_order)

    def project(self, text: str, domain: str, task: str) -> str:
        values, _, _ = self._ground(text, domain, task)
        return _canonical_json(values)

    def _ground(self, text: str, domain: str, task: str):
        if type(domain) is not str or type(task) is not str or (domain, task) not in self.enabled:
            raise ReviewRequired
        if (
            type(text) is not str or not 1 <= len(text) <= 65536
            or INVALID_CONTROL.search(text)
            or (_possible_ascii_cue(text, _INSTRUCTION_CUES) and INSTRUCTIONS.search(text))
        ):
            raise ReviewRequired
        required = TASKS[domain, task]
        values: dict[str, str | int] = {}
        evidence: dict[str, list[tuple[int, int]]] = {}
        source = _operative_source(text, domain, required, task)
        if source_authority.holds_use_limit(
            EMAIL.sub("", source) if "@" in source else source, task,
            _ancillary_clause, whole_record_only=True,
        ):
            raise ReviewRequired
        try:
            source = source_layout.normalize_labeled_layout(
                source, LAYOUT_ROLES[domain],
                lambda field, value: bool(_literal_pattern(field).fullmatch(_normalize(value))),
                nonoperative_heading=_nonoperative_layout_heading,
                operative_heading=lambda title: bool(OPERATIVE_HEADING.fullmatch(title.rstrip(":：=–—").strip())),
                private_conflict=lambda line: _private_conflict(_normalize(line), domain, required),
                extra_label=source_authority.is_scope_label,
            )
        except source_layout.UntrustedLayout:
            raise ReviewRequired from None
        ranges = list(_clause_ranges(source))
        if len(ranges) > 256:
            raise ReviewRequired
        private_block = False
        nonoperative_block = False
        end_of_clause = 0
        event_section = 0
        paragraph = 0
        clause_number = last_event_clause = 0
        event_anchors: dict[int, set[str]] = {}
        ambiguous_event_sections: set[int] = set()
        current_event_sections: set[int] = set()
        record_identifiers = {}
        personal_evidence: dict[int, event_facts.AppointmentEvidence] = {}
        dependent_facts: list[tuple[int, int, str, re.Match, tuple[int, int]]] = []
        for start, end in ranges:
            new_section = bool(start and SCOPE_SPACE.search(source, end_of_clause, start))
            if new_section:
                private_block = False
                nonoperative_block = False
            segment = _normalize(source[start:end]).strip(" \t\r,")
            if not segment:
                if domain == "personal" and text[start:end].strip():
                    last_event_clause = -1
                continue
            paragraph += new_section
            end_of_clause = end
            clause_number += 1
            if domain == "personal" and (new_section or last_event_clause != clause_number - 1):
                event_section += 1
            nonoperative = NONOPERATIVE_HEADING.match(segment)
            if nonoperative:
                nonoperative_block = True
                continue
            if nonoperative_block:
                continue
            reference = REFERENCE.fullmatch(segment)
            if reference:
                value = reference.group(1)
                if private_block or not MARKER.fullmatch(value) or value not in text:
                    raise ReviewRequired
                _record(values, "reference", value)
                continue
            if "@" in segment:
                segment = EMAIL.sub(lambda match: " " * len(match.group()), segment)
            annotation = (ANNOTATION.match(segment) or PRIVATE_HEADING.match(segment)
                          or ATTACHMENT_HEADING.match(segment))
            if annotation and not segment[annotation.end():].strip():
                private_block = True
                continue
            if (private_block or annotation or ATTACHMENT.match(segment)
                    or PRIVATE_NARRATIVE.search(segment)):
                if _private_conflict(segment, domain, required):
                    raise ReviewRequired
                continue
            # An authenticated request selects one case or borrower. Local
            # source text may still contain two distinct operative subjects.
            for category, identity in record_subjects.identities(segment, domain):
                if record_identifiers.setdefault(category, identity) != identity:
                    raise ReviewRequired
            if IDENTITY_LABEL.match(segment):
                if _private_conflict(segment, domain, required):
                    raise ReviewRequired
                continue
            if (source_authority.holds_use_limit(segment, task, _ancillary_clause)
                    or _disclaimed_source(segment) or UNATTESTED_SOURCE.search(segment)
                    or _embedded_assertion(segment, domain, required)):
                raise ReviewRequired
            if domain == "personal" and event_facts.separate_events(segment):
                raise ReviewRequired
            if domain == "personal" and (
                PERSONAL_METADATA.search(segment) or event_facts.EVENT_METADATA.search(segment)
                or event_facts.age_annotation(segment)
            ):
                # A timestamp for recording a visit is outside the actual
                # appointment event even when its literal type is identical.
                continue
            if domain == "personal" and event_facts.current_record_statement(segment):
                current_event_sections.add(event_section)
                last_event_clause = clause_number
                continue
            clues = _role_cues(segment, domain)
            event = {}
            referred = None
            proof = None
            if domain == "personal":
                record = personal_evidence.get(paragraph)
                if record is None:
                    record = personal_evidence[paragraph] = event_facts.AppointmentEvidence()
                record.observe(segment, set())
                referred = event_facts.referred_role(segment)
                event = event_facts.literals_in_event(
                    segment, DATE_VALUE, TIME_VALUE, DURATION, referred=referred,
                    current_record=event_section in current_event_sections,
                )
                if event and not any(field in required for field in event):
                    last_event_clause = clause_number
                    continue
                if referred is not None and referred not in required:
                    continue
                if referred is not None and referred not in event:
                    raise ReviewRequired
            selected = any(field in required for field, _ in clues)
            if not clues:
                proof = _concept_proof(segment, domain)
                if proof and proof[0] not in required:
                    continue
            real_selection = selected or proof or event or (
                domain == "personal" and EVENT.search(segment) and EVENT_TIME.search(segment)
            )
            if not real_selection:
                if not clues and _background_requires_review(segment, domain):
                    raise ReviewRequired
                continue
            if (
                "?" in segment or UNCERTAIN.search(segment)
                or OTHER_SUBJECT.search(segment)
                or FOREIGN_CURRENCY.search(segment)
                or (domain == "personal" and (
                    OTHER_TIME_ZONE.search(segment) or event_facts.TENTATIVE_EVENT.search(segment)
                    or event_facts.OTHER_EVENT.search(segment)
                    or (event_facts.PLANNED_EVENT.search(segment) and
                        (any(field in ("appointment_date", "start_time") for field in event)
                         or any(field in ("appointment_date", "start_time") for field, _ in clues)))
                ))
                or (domain == "legal" and (any(field == "filing_date" for field, _ in clues)
                    or (proof and proof[0] == "filing_date"))
                    and PENDING_FILING.search(segment))
                or (domain == "legal" and "deadline_date" in required
                    and any(field == "deadline_date" for field, _ in clues)
                    and concept_facts.ambiguous_deadline_subject(segment, DATE_VALUE))
            ):
                raise ReviewRequired
            if not event and not proof and _is_header(segment, clues):
                continue
            if referred is not None:
                dependent_facts.append((event_section, paragraph, referred, event[referred], (start, end)))
                last_event_clause = clause_number
                continue
            fields = set()
            if proof:
                field, match = proof
                _claim(values, field, match, self.date_order)
                fields.add(field)
            if domain == "personal" and not event and DATE_VALUE.search(segment) and EVENT_TIME.search(segment):
                role_fields = {field for field, _ in clues}
                if not {"appointment_date", "start_time"} <= role_fields:
                    raise ReviewRequired
            for field, match in event.items():
                if field in required:
                    _claim(values, field, match, self.date_order)
                    fields.add(field)
            for index, (field, clue) in enumerate(clues):
                name = clue.group().casefold()
                if field not in required or field in event:
                    continue
                if domain == "personal" and event_facts.unbound_role(
                    name, segment[:clue.start()],
                    continued=event_section in event_anchors,
                ):
                    raise ReviewRequired
                next_start = clues[index + 1][1].start() if index + 1 < len(clues) else len(segment)
                before = segment[:clue.start()] if not index else ""
                if domain == "banking" and AMOUNT_ROLE_MODIFIER.search(before):
                    raise ReviewRequired
                try:
                    guard = ROLE_REQUIREMENTS.get(name)
                    if guard and not guard.search(segment):
                        raise ReviewRequired
                    fields.update(_extract_fact(
                        field, before, segment[clue.end():next_start], values, required, self.date_order,
                    ))
                except ReviewRequired:
                    if len(clues) != 1:
                        raise
                    proof = _concept_proof(segment, domain)
                    if not proof or proof[0] != field:
                        raise
                    _claim(values, field, proof[1], self.date_order)
                    fields.add(field)
            for field in fields:
                evidence.setdefault(field, []).append((start, end))
            if domain == "personal" and fields:
                record.observe(segment, fields)
                record.labels.update(field for field, clue in clues if field in fields
                                     and event_facts.explicit_role_label(field, clue.group()))
                last_event_clause = clause_number
                anchor_roles = fields.intersection(("appointment_date", "start_time"))
                if not event_facts.EVENT_MENTION.search(segment):
                    anchor_roles.discard("start_time")
                if anchor_roles:
                    anchored = event_anchors.setdefault(event_section, set())
                    if anchored & anchor_roles:
                        ambiguous_event_sections.add(event_section)
                    anchored.update(anchor_roles)
        for section, owner_paragraph, field, match, span in dependent_facts:
            if section not in event_anchors or section in ambiguous_event_sections:
                raise ReviewRequired
            _claim(values, field, match, self.date_order)
            evidence.setdefault(field, []).append(span)
            personal_evidence[owner_paragraph].roles.add(field)
        if not set(required) <= values.keys():
            raise ReviewRequired
        if domain == "personal" and not event_facts.one_appointment(personal_evidence.values(), set(required)):
            raise ReviewRequired
        if domain == "banking" and task == "affordability" and not values["monthly_income"]:
            raise ReviewRequired
        if domain == "legal" and task == "deadline" and values["filing_date"] > values["deadline_date"]:
            raise ReviewRequired
        if domain == "personal" and task == "schedule":
            hour, minute = map(int, str(values["start_time"]).split(":"))
            if 60 * hour + minute + int(values["duration_minutes"]) >= 1440:
                raise ReviewRequired
        return values, evidence, source

    def corroborate_hints(self, text: str, domain: str, task: str, spans) -> str:
        """Validate local suggestions against all independently grounded evidence."""
        values, evidence, source = self._ground(text, domain, task)
        expected = set(TASKS[domain, task]) - {"currency"}
        seen = set()
        for proposal in spans:
            field, start, end = proposal.field, proposal.start, proposal.end
            if (
                type(field) is not str or field not in expected or field in seen
                or type(start) is not int or type(end) is not int
                or not 0 <= start < end <= len(text)
                or source[start:end] != text[start:end]
                or not any(first <= start and end <= last for first, last in evidence.get(field, ()))
            ):
                raise ReviewRequired
            quote = _normalize(text[start:end])
            for match in _literal_pattern(field).finditer(quote):
                try:
                    value, _ = _literal_value(field, match, self.date_order)
                except ReviewRequired:
                    continue
                if value == values[field]:
                    break
            else:
                raise ReviewRequired
            seen.add(field)
        if seen != expected:
            raise ReviewRequired
        return _canonical_json(values)
