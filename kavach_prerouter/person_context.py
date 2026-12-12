"""Person-name evidence from bounded payment, care and personnel relationships."""

import re
import unicodedata
from dataclasses import dataclass

from .errors import GatewayError
from .structural_packs import MAX_PROTECTED_SPANS, MAX_PROTECTED_VALUES


_LATIN_WORD = r"[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'’-]{1,39}"
_DEVANAGARI_WORD = r"[\u0904-\u0939\u0958-\u0961\u0972-\u097f][\u0900-\u0963\u0972-\u097f]{1,39}"
_PERSON = rf"(?:{_LATIN_WORD}(?:[ \t]+{_LATIN_WORD}){{1,3}}|{_DEVANAGARI_WORD}(?:[ \t]+{_DEVANAGARI_WORD}){{1,3}})"
_SINGLE_OR_FULL_NAME = rf"(?:{_PERSON}|{_LATIN_WORD}|{_DEVANAGARI_WORD})"
_LEFT = r"(?<![\w\u0900-\u097f'’-])"
_END = r"(?=[ \t]*(?:[.,;!?।|\r\n]|$))"
_CLAUSE = r"(?:^|[.;!?।\n])[ \t]*"
_PAYMENT_ACTIONS = ("payable", "paid", "returned", "remitted", "credited", "transferred", "disbursed")
_PERSON_ACTIONS = ("confirmed", "reported", "requested", "submitted", "signed", "attended", "visited", "received")
_PAYEE = re.compile(
    rf"{_LEFT}(?i:(?:payment|remittance|transfer|rebate|refund|proceeds|funds|settlement|amount|salary)"
    r"(?:[ \t]+(?:is|are|was|were|be|made|shall|will|must|to)){0,4}[ \t]+"
    rf"(?:{'|'.join(_PAYMENT_ACTIONS)})[ \t]+to)[ \t]+"
    rf"(?P<name>{_PERSON})(?:{_END}|(?=[ \t]+(?i:on|by|after|once)[ \t]+))"
)
_SUBJECT = re.compile(
    rf"{_LEFT}(?i:(?:patient|claimant|applicant|employee|cardholder|account[ \t]+holder))[ \t]+"
    rf"(?P<name>{_PERSON})[ \t]+(?i:{'|'.join(_PERSON_ACTIONS)})"
    r"(?=[ \t]+)"
)
_DISCUSSION = re.compile(
    rf"{_CLAUSE}(?P<name>{_PERSON})[ \t]+(?i:"
    r"(?:asked|enquired|inquired)[ \t]+(?:why|about|whether)[ \t]+"
    r"(?:(?:the|his|her|their|a)[ \t]+)?(?:repayment|loan|payroll|benefit|claim|treatment|leave)[ \t]+"
    r"|(?:came|checked[ \t]+in|arrived)[ \t]+(?:to|at)[ \t]+the[ \t]+"
    r"(?:clinic|day[ \t]+unit|ward|care[ \t]+unit|medical[ \t]+center)[ \t]+for[ \t]+(?:his|her|their)[ \t]+)"
)
_HINDI_RELATIONSHIPS = (
    re.compile(rf"{_LEFT}(?:हक[़]?दार|लाभार्थी|अधिकृत[ \t]+हस्ताक्षरकर्ता)[ \t]+"
               rf"(?P<name>{_PERSON})[ \t]+(?:हैं|है){_END}"),
    re.compile(rf"{_LEFT}(?:राशि|भुगतान|धनराशि)[ \t]+(?P<name>{_PERSON})[ \t]+"
               r"के[ \t]+(?:पक्ष|नाम|खाते)[ \t]+में[ \t]+(?:भेज[ीे]|जमा|अदा|जानी)"),
    re.compile(rf"{_LEFT}(?:नमूना[ \t]+लिया[ \t]+गया|जाँच[ \t]+की[ \t]+गई)[,，]?[ \t]+"
               rf"(?:वे|वह)[ \t]+(?P<name>{_PERSON})[ \t]+(?:हैं|है){_END}"),
    re.compile(rf"{_LEFT}(?:हाज़िरी|हाजिरी|उपस्थिति|रजिस्टर|रसीद|स्वीकृति)[ \t]+पर[ \t]+"
               rf"(?P<name>{_PERSON})[ \t]+ने[ \t]+(?:हस्ताक्षर|दस्तख़त|दस्तखत)[ \t]+(?:किए|किया|किये)"),
    re.compile(rf"{_CLAUSE}(?P<name>{_DEVANAGARI_WORD}[ \t]+{_DEVANAGARI_WORD})[ \t]+ने[ \t]+"
               r"[^.!?।\n]{0,64}?(?:रसीद|वेतन[ \t]+पर्ची|जाँच[ \t]+रिपोर्ट|दावा[ \t]+फॉर्म)"
               rf"[ \t]+(?:माँगी|मांगी|माँगा|मांगा|माँगे){_END}"),
)
_ALIASES = (
    re.compile(rf"{_LEFT}(?i:(?:patient|employee|applicant|cardholder|client|claimant)[ \t]+"
               r"(?:uses[ \t]+(?:the[ \t]+)?(?:name|alias)|goes[ \t]+by))[ \t]+"
               rf"(?P<name>{_PERSON})(?:{_END}|(?=[ \t]+(?i:when|on|in|during)[ \t]+))"),
    re.compile(rf"{_LEFT}(?:कार्डधारक|कर्मचारी|रोगी|मरीज़|आवेदक)[ \t]+"
               r"(?:इस[ \t]+(?:बातचीत|कॉल|मामले)[ \t]+में[ \t]+)?"
               rf"(?P<name>{_PERSON})[ \t]+नाम[ \t]+इस्तेमाल[ \t]+(?:करते|करती)[ \t]+हैं{_END}"),
    re.compile(rf"{_LEFT}(?:अपना|अपनी)[ \t]+(?:प्रचलित[ \t]+)?(?:नाम|उपनाम)[ \t]+"
               rf"(?P<name>{_PERSON})[ \t]+बताया{_END}"),
)
_NAMED_ALIAS = (
    re.compile(rf"{_CLAUSE}(?P<actor>{_PERSON})[ \t]+(?i:"
               r"gave[ \t]+the[ \t]+name|uses[ \t]+the[ \t]+alias|goes[ \t]+by)[ \t]+"
               rf"(?P<name>{_SINGLE_OR_FULL_NAME})(?:{_END}|(?=[ \t]+(?i:at|on|in|when|during)[ \t]+))"),
    re.compile(rf"{_CLAUSE}(?P<actor>{_DEVANAGARI_WORD}[ \t]+{_DEVANAGARI_WORD})[ \t]+ने[ \t]+"
               r"(?:[^.!?।\n]{1,64}?[ \t]+में[ \t]+)?(?:नाम|उपनाम)[ \t]+"
               rf"(?P<name>{_SINGLE_OR_FULL_NAME})[ \t]+(?:रखा|बताया|दर्ज[ \t]+किया)[ \t]+है{_END}"),
)
_PUBLIC_WORDS = frozenset("""
    bank board bureau clinic committee company corp corporation council department desk division foundation fund group
    holdings hospital incorporated institute ledger limited llc ltd office operations partners service services station team
    the trust unit
    अस्पताल कार्यालय केंद्र केन्द्र कंपनी कोष टीम ट्रस्ट विभाग बैंक मंडल समिति सेवा संस्था
""".split())
_PERSON_ADDRESS = re.compile(r"\b(?:call(?:[ \t]+back)?|ask[ \t]+for|speak[ \t]+with|contact)[ \t]+$", re.IGNORECASE)
_HINDI_PERSON_ADDRESS = re.compile(
    r"^[ \t]+(?:को[ \t]+(?:फोन|कॉल|अगले[ \t]+दिन[ \t]+कॉल|संपर्क)|"
    r"की[ \t]+(?:अगली[ \t]+पाली|अगली[ \t]+मुलाकात|नियुक्ति))(?![\w\u0900-\u097f])"
)
_POSSESSIVE = re.compile(r"['’]s(?![\w'’-])")
# A nearby name label can boost a detached first word in a hyphenated
# scheduling instruction. Exempt only that exact prefix in a timed clause.
_SCHEDULED_ACTION = re.compile(
    rf"{_CLAUSE}(?:(?P<follow>Follow)-(?:up|through)|(?P<check>Check)-(?:in|out|up)|"
    r"(?P<call>Call)-back|(?P<pick>Pick)-up|(?P<drop>Drop)-off|(?P<sign>Sign)-off)"
    r"[ \t]+(?:(?:due|scheduled)[ \t]+)?(?:in|after|within)[ \t]+[0-9]{1,4}[ \t]+"
    r"(?:minute|hour|day|week|month|year)s?\b", re.IGNORECASE,
)
_SERVICE_WEEKDAY = re.compile(
    r"\b(?:desk|branch|office|site|counter|store|entrance|facility)[ \t]+"
    r"(?:(?:is|was|will[ \t]+be)[ \t]+)?(?:closed|open)[ \t]+(?:on[ \t]+)?"
    rf"(?P<public>Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday){_END}",
    re.IGNORECASE,
)
_PUBLIC_QUEUE_PREFIX = re.compile(
    r'"public[_ -](?:queue|routing|signage|batch)"[ \t]*:[ \t]*"(?P<public>[A-Z]{2,16})[-_][A-Z0-9-]*[0-9]"'
    r'|(?P<prefix>[A-Z]{2,16})[-_][A-Z0-9-]*[0-9][ \t]+सार्वजनिक[ \t]+(?:लागत-केंद्र|कतार|बैच)[ \t]+का[ \t]+कोड'
)
_PUBLIC_ATM = re.compile(
    r"\b(?P<public>ATM)[ \t]+(?:सुबह|दोपहर|शाम)(?:[ \t]+को)?[ \t]+(?:खुलेगा|खुला|बंद)"
)
_AFTER_ID = re.compile(r"(?<=[0-9]{4}[ -])(?P<public>[A-Z]\.[ \t]+(?:The|A|An))(?=[ \t]+)")


@dataclass(frozen=True, slots=True)
class People:
    names: frozenset[str] = frozenset()
    given_aliases: frozenset[str] = frozenset()

    def __or__(self, other):
        return People(self.names | other.names, self.given_aliases | other.given_aliases)


def _looks_personal(name: str) -> bool:
    return not any(word.casefold() in _PUBLIC_WORDS for word in name.split())


def discover(text: str) -> People:
    if len(text) < 16:
        return People()
    lower = text.lower()
    patterns, alias_patterns = [], []
    if "to" in lower and any(cue in lower for cue in _PAYMENT_ACTIONS):
        patterns.append(_PAYEE)
    if any(cue in lower for cue in _PERSON_ACTIONS):
        patterns.append(_SUBJECT)
    if any(cue in lower for cue in ("asked", "enquired", "inquired", "came", "checked", "arrived")):
        patterns.append(_DISCUSSION)
    if "uses" in lower or "goes" in lower:
        alias_patterns.append(_ALIASES[0])
    named_aliases = [_NAMED_ALIAS[0]] if any(cue in lower for cue in ("gave", "goes", "uses")) else []
    if not text.isascii():
        if any(cue in text for cue in ("है", "खाते", "पक्ष", "हस्ताक्षर", "दस्तख़त", "दस्तखत", "माँग", "मांग")):
            patterns.extend(_HINDI_RELATIONSHIPS)
        if "नाम" in text or "उपनाम" in text:
            alias_patterns.extend(_ALIASES[1:])
            named_aliases.append(_NAMED_ALIAS[1])
    names = {match["name"] for pattern in patterns for match in pattern.finditer(text)
             if _looks_personal(match["name"])}
    aliases = {match["name"] for pattern in alias_patterns for match in pattern.finditer(text)
               if _looks_personal(match["name"])}
    for pattern in named_aliases:
        for match in pattern.finditer(text):
            if _looks_personal(match["actor"]) and _looks_personal(match["name"]):
                names.add(match["actor"])
                aliases.add(match["name"])
    given_aliases = frozenset(parts[0] for name in aliases if len(parts := name.split()) > 1)
    return People(frozenset(names | aliases), given_aliases)


def public_spans(text: str) -> set[tuple[int, int]]:
    """Disambiguate operational labels from names in the pattern detector."""
    spans = {match.span("public") for match in _SERVICE_WEEKDAY.finditer(text)}
    if "-" in text:
        spans.update(match.span(match.lastgroup) for match in _SCHEDULED_ACTION.finditer(text))
    if "ATM" in text:
        spans.update(match.span("public") for match in _PUBLIC_ATM.finditer(text))
    if '"public' in text or "सार्वजनिक" in text:
        spans.update(match.span(match.lastgroup) for match in _PUBLIC_QUEUE_PREFIX.finditer(text))
    if ". " in text:
        spans.update(match.span("public") for match in _AFTER_ID.finditer(text))
    return spans


def spans(text: str, people: People) -> set[tuple[int, int]]:
    if len(people.names) > MAX_PROTECTED_VALUES:
        raise GatewayError(422, "too_many_protected_values")

    def occurrences(value):
        start = text.find(value)
        while start >= 0:
            end = start + len(value)
            if (start == 0 or not _word(text[start - 1])) and (
                end == len(text) or not _word(text[end]) or _POSSESSIVE.match(text, end)
            ):
                yield start, end
            start = text.find(value, end)

    found = set()

    def add(bounds):
        found.add(bounds)
        if len(found) > MAX_PROTECTED_SPANS:
            raise GatewayError(422, "too_many_protected_values")

    for name in people.names:
        for bounds in occurrences(name):
            add(bounds)
    for alias in people.given_aliases:
        for start, end in occurrences(alias):
            if _PERSON_ADDRESS.search(text[max(0, start - 24):start]) or _HINDI_PERSON_ADDRESS.match(text[end:end + 32]):
                add((start, end))
    return found


def _word(char: str) -> bool:
    return char.isalnum() or char in "_'’-\u200c\u200d" or (
        not char.isascii() and unicodedata.category(char).startswith("M")
    )
