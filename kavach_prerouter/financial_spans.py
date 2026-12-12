"""Compact profile only. Mark complete financial values and credential candidates."""

import re

# Include the unit on both sides of a monetary value. An isolated currency
# word (as in a conversion question) is not evidence of a private balance.
_AMOUNT = r"[+-]?\d++(?:[.,]\d++)*+(?:[kKmMbB])?"
_UNIT = (
    r"(?:(?:US|AU|CA|HK|NZ|NT|RD|MX|SG|R|J|S|A|C)?\$|[£¥¢ƒ฿﷼\u20a0-\u20c0]|"
    r"(?i:руб|kr|zł|Rbl|Bs|Gs|Nu|Rp|Rs|Php|ман|B/\.)|"
    r"(?:USD|GBP|EUR|INR|JPY|AUD|CAD|SGD|HKD|NZD|CHF|CNY|RMB|MXN|BRL|AED|ZAR|"
    r"RUB|KRW|IDR|PHP|THB|TWD|MYR|TRY|BDT|PKR|SAR|PLN|SEK|NOK|DKK)|"
    r"(?:[A-Z][a-z]{1,20} ){0,2}(?i:dollars?|pounds?|euros?|rupees?|yen|yuan|pesos?|"
    r"francs?|dinars?|dirhams?|naira|leu|kwacha|manat|rand|sheqel|escudo))"
)
_MONEY = re.compile(
    rf"(?<!\w)(?:{_UNIT}[ \t]*+{_AMOUNT}|{_AMOUNT}[ \t]*+{_UNIT})(?!\w)"
)
_BANK = re.compile(
    r"\b(?:acc\.?|acct\.?|account|insurance|policy|card|bank reference|payment reference)"
    r"(?:[ \t]+(?:with(?: a)?|ending(?: in)?|status|number|no\.?|id)){0,2}"
    r"[ \t,:=#()-]{1,8}(?P<value>\d{6,18}(?:-\d{2,8}){0,3})(?![\w-])", re.I,
)
_ISSUER = re.compile(
    r"\b(?:issued by|issuer|payments? (?:via|through|with)|card provider)[ \t:=-]+"
    r"(?P<value>visa|master[ _-]?card|amex|american[ _-]express|discover|jcb|diners club|maestro|unionpay)\b",
    re.I,
)
_PIN = re.compile(
    r"\b(?:pin|passcode|cvv|cvc|otp|security code|access code|verification code|authentication code)"
    r"(?:[ \t]+(?:of|is|was|being|to|equals|provided|number)){0,2}[ \t(:=#–—-]+"
    r"(?P<value>\d{3,8})(?!\w)", re.I,
)
_CARD_CODE = re.compile(
    r"\b\d{13,19}(?:, | (?:and |with |and associated ))(?P<value>\d{3,4})\b", re.I,
)
# A key may be given without a label. Require mixed classes and multiple
# changes of case to avoid catching ordinary references and product names.
_OPAQUE = re.compile(r"(?<![\w-])[A-Za-z0-9_-]{10,128}(?![\w-])")
_ACCESS = re.compile(r"\b(?:password|passphrase|credentials?|access|login|authenticate|sign in)\b", re.I)


def spans(text):
    for match in _MONEY.finditer(text):
        yield match.span()
    for pattern in (_BANK, _ISSUER, _PIN, _CARD_CODE):
        for match in pattern.finditer(text):
            yield match.span("value")
    for match in _OPAQUE.finditer(text):
        value = match[0]
        if re.fullmatch(r"[a-z]*(?:[A-Z][a-z]+)+[0-9]*", value):
            continue
        letters = [c.isupper() for c in value if c.isalpha()]
        if sum(letters) < 2 or letters.count(False) < 2:
            continue
        if sum(a != b for a, b in zip(letters, letters[1:])) < 4:
            continue
        a, b = match.span()
        if any(c.isdigit() for c in value) or _ACCESS.search(text, max(0, a - 64), b + 32):
            yield a, b
