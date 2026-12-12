"""Check access strings and contextual code candidates in the compact profile."""
import re

# Explicit key/value forms in Markdown, delimited tables and config files.
_FIELD = re.compile(
    r"""(?i)(?<![a-z0-9])(?:password|passwd|pwd|passphrase|(?:access|refresh|auth|session|service)[ _-]?token|"""
    r"""(?:api|secret|access|private)[ _-]?key|client[ _-]?secret|(?:csrf|xsrf|jwt)[ _-]?token|"""
    r"""session[ _-]?(?:key|id|cookie)|(?:access|backup|recovery|verification)[ _-]?code|otp|pin|cvv)"""
    r"""["'*`]{0,3}[ ]*+[:=|\t][ ]*+(?:\*\*[ ]++)?(?:"(?P<quoted>[^"\r\n]{1,512})"|"""
    r"""'(?P<single>[^'\r\n]{1,512})'|`(?P<code>[^`\r\n]{1,512})`|"""
    r"""(?P<plain>[^\s"'|`;,<>}\]]{3,512})(?!\w))"""
)
# Short confirmation codes are also ordinary counts. Require both a credential
# cue and an instruction whose operand ends before any unit of measurement.
_CONFIRM = re.compile(
    r"\b(?:enter|type|confirm|verify|provide|prepare|share)[ \t]+(?:your[ \t]+)?"
    r"(?P<value>\d{3,4})(?=$|[.!?;,](?!\d)|[ \t]+(?:when|where|on)\b)", re.I,
)
_PAYMENT = re.compile(r"\b(?:\d{13,19}|password|credentials?|cvv|cvc|otp|pin|(?:credit|debit) card)\b", re.I)
_SUFFIX = re.compile(
    r"\b(?:files?|records?|accounts?|numbers?|references?)\b[^.!?;\r\n]{0,64}?"
    r"\bending (?:in|with) (?P<value>\d{3,6})\b(?![./-]\d)", re.I,
)
_TOKEN = re.compile(r"(?<![\w-])[A-Za-z0-9_-]{10,128}(?![\w-])")
_CUE = re.compile(
    r"\b(?:verify|authenticate|log in|sign in|unlock|password|passphrase|"
    r"temporary|one[- ]time|credentials?|access)\b", re.I,
)
_CAMEL = re.compile(r"[a-z]*(?:[A-Z][a-z]+)+[0-9]*")


def spans(text):
    """Supplement direct assignments without masking ordinary product names."""
    for match in _CONFIRM.finditer(text):
        if _PAYMENT.search(text, max(0, match.start() - 128), match.start()):
            yield match.span("value")
    for match in _SUFFIX.finditer(text):
        if not 1900 <= int(match["value"]) <= 2100:
            yield match.span("value")
    for match in _FIELD.finditer(text):
        a, b = match.span(match.lastgroup)
        if match.lastgroup == "plain":
            value = text[a:b].removesuffix(".")
            if not any(c.isdigit() or c in "_@#$%&*+" for c in value):
                continue
            b = a + len(value)
        yield a, b
    for match in _TOKEN.finditer(text):
        value = match[0]
        if _CAMEL.fullmatch(value) or len(set(value)) < 7:
            continue
        # Count digit transitions separately. Ignoring digits makes generated
        # credentials with a single uppercase letter look like ordinary words.
        classes = [0 if c.isdigit() else 1 if c.isupper() else 2 for c in value if c.isalnum()]
        if 1 not in classes or 2 not in classes:
            continue
        changes = sum(a != b for a, b in zip(classes, classes[1:]))
        start = match.start()
        if classes.count(0) >= 2 and changes >= 5:
            yield match.span()
        elif changes >= 3 and classes.count(1) >= 3 and classes.count(2) >= 3:
            if _CUE.search(text, max(0, start - 64), start):
                yield match.span()
