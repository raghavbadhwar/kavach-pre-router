"""Compact-profile supplemental spans, in original character coordinates."""
import re

from ._profile_terms import TERMS

# Keep occupational and demographic vocabulary out of general instructions.
# Restrict matching to the local personal context and explicit declarations.
_PERSONAL = re.compile(
    r"\b(?:i am|i'm|he is|she is|they are|identif(?:y|ies) as|works? as|employed as|"
    r"my|your|his|her|their|occupation|profession|employee|patient|applicant|resident|client|"
    r"ethnicity|religion|gender|education|affiliation|political views?|orientation|marital status)\b",
    re.I,
)


def phrase_pattern(terms):
    """Group literal alternatives by initial, retaining longest-first matches."""
    groups = {}
    for term in sorted(terms, key=lambda t: (-len(t), t)):
        groups.setdefault(term[0], []).append(re.escape(term[1:]))
    branches = [re.escape(key) + "(?:" + "|".join(rest) + ")" for key, rest in groups.items()]
    return re.compile(r"\b(?:" + "|".join(branches) + r")\b", re.I)


_TERMS = phrase_pattern(TERMS)
_ATTRIBUTES = re.compile(
    r"\b(?!(?:female|male) (?:connector|socket|plug|adapter|thread)s?\b)"
    r"(?:female|male|transgender|cisgender|non[- ]binary|genderfluid|genderqueer|"
    r"heterosexual|bisexual|pansexual|asexual|homosexual|transmasculine|transfeminine)\b"
    r"|\b\d{1,3}[ -](?:years?|months?)[ -]old\b"
    r"|\b(?:bachelor's|master's|doctoral|associate's) degree\b", re.I,
)
_AGE = re.compile(r"\b(?:aged?|age is)[: ]+(?P<value>[0-9]{1,3}(?: years?)?)\b", re.I)
_ACCOUNT = re.compile(
    r"\b(?:(?:personal |home |auto |student |business )?loan|checking|savings|credit card|"
    r"money market|investment|deposit|retirement) account\b(?! (?:types?|options?|features?|requirements?)\b)", re.I,
)
_ACCOUNT_NUMBER = re.compile(
    r"\b(?:account|a/c|credit(?:ed)? to|debit(?:ed)? from|transfer(?:red)? to)"
    r"(?: number| no\.?)?[, :=#\t]{1,6}(?P<value>\d{6,18})\b", re.I,
)
CARD_NETWORK = (r"(?:visa|master[ _-]?card|amex|american[ _-]express|discover|jcb|diners[ _-]club|"
                r"maestro|union[ _-]?pay|rupay|dankort|instapayment|mir)")
_ISSUER = re.compile(
    rf"\b{CARD_NETWORK}"
    r"\b(?=[ \t]+(?:(?:credit|debit) )?(?:card\b|\d{4}|ending in\b))", re.I,
)
_TIME = re.compile(
    r"\b(?:[01]?\d|2[0-3])(?:h[0-5]\d|[ \t]+o['’]clock(?:[ \t]+[ap]m)?)\b", re.I,
)


_PROFILE_FIELD = re.compile(
    r"(?i:\b(?:country of (?:residence|birth|origin)|nationality|preferred language|"
    r"native language|mother tongue|home state|county of residence|resides in|lives in)\b"
    r"[ \t]*+(?:is\b|[:=])?[ \t]*+)"
    r"(?P<value>[A-Z][a-zA-Z'-]{1,30}(?:[ \t]+[A-Z][a-zA-Z'-]{1,30}){0,3})\b"
)
_MAILING = re.compile(
    r"\b[A-Z]{2}[ \t]+[0-9]{5}(?:-[0-9]{4})?(?:[, \n\t]{1,4}(?:USA|United States(?: of America)?))?\b"
)
# Keep the currency unit available for conversion and comparison.
_MONEY = re.compile(
    r"(?:[$£€¥₹₩₽₿₺₱₪₫฿﷼]|\b(?:CHF|CAD|AUD|NZD|HKD|SGD|USD|EUR|GBP|JPY|INR|CNY))"
    r"[ \t]*(?P<value>\d+(?:[.,]\d+)*(?:[kKmMbB])?)(?!\w)", re.I,
)


def spans(text):
    for pattern in (_ATTRIBUTES, _ACCOUNT, _ISSUER, _TIME, _MAILING):
        for match in pattern.finditer(text):
            yield match.span()
    for pattern in (_ACCOUNT_NUMBER, _PROFILE_FIELD, _MONEY, _AGE):
        for match in pattern.finditer(text):
            yield match.span("value")
    for match in _TERMS.finditer(text):
        prefix = text[max(0, match.start() - 72):match.start()]
        if _PERSONAL.search(re.split(r"[.!?;\r\n]", prefix)[-1]):
            yield match.span()
