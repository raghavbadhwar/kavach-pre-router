"""Additional English credential cues for reversible masking and reply checks."""

import re

from .errors import GatewayError

# Preserve separators in the value. Masking separate groups can expose the
# length and leave the last group visible when a detector stops at a space.
_CODE = (r"(?:pin|otp|cvv2?|cvc2?|passcode|one[ _-]?time[ _-]?(?:code|password|pin)|"
         r"(?:security|verification|authentication|confirmation|recovery|backup|2fa|mfa)[ _-]?code)")
_ACCOUNT = (r"(?:(?:account|acct|a/c|card|routing|aba|iban)"
            r"(?:[ _-]?(?:number|no|id|code))?|sort[ _-]?code)")
_LOGIN = (r"(?:user[ _-]?(?:name|id)|login[ _-]?(?:name|id)|screen[ _-]?name|"
          r"handle|password|passwd|passphrase|pwd|access[ _-]?key|api[ _-]?key|client[ _-]?secret|access[ _-]?token)")
_GAP = r"""["']?[ \t]*(?:(?:is|was|equals|ending in)\b[ \t]*)?(?:[:=#–—-][ \t]*)?["'\x60]?"""
_DIGITS = r"\d(?:[ \t-]?\d){2,18}(?!\w)"
_NUMBER = re.compile(rf"\b(?:{_CODE}|{_ACCOUNT})\b\.?{_GAP}(?P<value>{_DIGITS})", re.I)
# A purpose may intervene between a verification label and its digits.
_PURPOSE_CODE = re.compile(
    rf"\b{_CODE}\b[ \t]+for[ \t]+[^:;!?\r\n]{{1,64}}?(?:[ \t]+(?:is|was)\b|[:=])"
    rf"[ \t]*(?P<value>{_DIGITS})", re.I,
)
# In a line-oriented record the field, not the first space, bounds a
# passphrase. Quoted values keep the narrower delimiter-aware parser.
_PHRASE_LINE = re.compile(
    r"^[ \t]*(?:[a-z][\w-]*[ \t]+){0,3}pass[ _-]?phrase[ \t]*[:=—–][ \t]*+"
    r"""(?P<value>[^\s"'`“‘<][^\r\n;|]{0,510}\S)[ \t]*\r?$""", re.I | re.M,
)
_REVERSE = re.compile(
    rf"(?<!\w)(?P<value>{_DIGITS})[ \t]+(?:is|as)[ \t]+(?:(?:your|my|the)[ \t]+)?"
    rf"(?:{_CODE}|{_ACCOUNT})\b", re.I,
)
_VERIFY = re.compile(
    r"\b(?:enter|use|type)[ \t]+(?P<value>\d(?:[ -]?\d){3,7})[ \t]+"
    r"to[ \t]+(?:verify|authenticate|sign in|log in|login|unlock)\b", re.I,
)

# A direct assignment can be entirely alphabetic. In ordinary prose require
# stronger evidence so that instructions like "password requirements" survive.
_ASSIGNED = re.compile(
    rf"""\b{_LOGIN}\b\*{{0,2}}(?:[ \t]+for[ \t]+[^:.\r\n]{{1,64}}?)?["']?[ \t]*"""
    r"""(?:[:=—–]|\b(?:is|was|to)\b|(?<=[ \t])(?=["'\x60]))[ \t]*"""
    r"""(?:"(?P<double>(?:\\.|[^"\\\r\n])++)"|'(?P<single>[^'\r\n]++)'|"""
    r"""`(?P<code>[^`\r\n]++)`|(?P<bare>[^\s,;\]}"']+))""", re.I,
)
# An instruction may put the credential before its label. Keep embedded
# punctuation intact, including punctuation absent from typical identifiers.
_BEFORE_LABEL = re.compile(
    r"\b(?:use|set|enter|type|choose|provide)[ \t]+"
    r"""(?P<value>“[^”\r\n]{1,512}”|‘[^’\r\n]{1,512}’|"[^"\r\n]{1,512}"|'[^'\r\n]{1,512}'|`[^`\r\n]{1,512}`|[^\s]{1,512})"""
    r"[ \t]+(?:as|for)[ \t]+(?:(?:the|a|my|our|your|new|temporary|access)[ \t]+){0,3}"
    r"(?:password|passphrase|passwd|pwd|pin|passcode|api[ _-]?key|access[ _-]?token)\b", re.I,
)
_WRAPPED = re.compile(
    rf"\b(?:{_LOGIN}|{_CODE})\b[ \t]*(?:(?:is|was|to)\b|[:=])?[ \t]*"
    r"(?:“(?P<double>[^”\r\n]{1,512})”|‘(?P<single>[^’\r\n]{1,512})’|"
    r"\((?P<paren>[^()\r\n]{1,512})\))", re.I,
)
_IMPLICIT = re.compile(
    rf"""\b(?:{_LOGIN}s?|user|log[ \t]+in[ \t]+as|signed[ \t]+in[ \t]+as)\b,?[ \t]++"""
    r"(?:(?:such as|like|provided is)[ \t]++)?"
    r"""(?P<value>[^\s,;"']{3,256})(?![^\s,;"'])""", re.I,
)
_HANDLE = re.compile(r"(?<![\w.+-])(?P<value>@[\w]+(?:[.-]\w+)*)(?!\w)")
_BANK_CODE = re.compile(
    rf"(?i:\b(?:iban|(?:account|acct)(?:[ _-]?(?:id|number|no))?)\b[.,]?{_GAP})"
    r"(?P<value>[A-Z]{2}\d{2}(?:[ -]?[A-Z0-9]{1,4}+){3,8}|"
    r"[A-Z]{1,6}[-_]?[0-9]{4,18})(?!\w)",
)

_SWIFT = re.compile(
    r"(?i:\b(?:swift(?:[ /_-]?bic)?|bic)(?:[ _-]?code)?\b\*{0,2}[,\x22']?[ \t]*+"
    r"(?:(?:is|was|equals)\b[ \t]*+)?[:=#–—-]?\*{0,2}[ \t]*+[\x22'`]?)"
    r"(?P<value>[A-Z]{6}[A-Z0-9]{2,6}|(?i:[a-z]{6}[a-z0-9]{2}(?:[a-z0-9]{3})?))(?!\w)",
)


# Require a digit for prose identifiers. This keeps instructions like
# "review the license number format" out of the vault.
_IDENTIFIER = re.compile(
    rf"\b(?:{_CODE}(?: code)?|(?:vat|tax|employee|customer|patient|client|member|device|biometric|vehicle|unique|badge|policy)"
    r"[ _-]?(?:id(?:entifier)?|number)|(?:certificate[ _-]?)?licen[cs]e[ _-]?(?:number|plate)|"
    r"health plan(?: beneficiary)? numbers?|medical record number|mrn|vrm|vin)\b\)?"
    r"(?:[ \t]+for[ \t]+[^:=;,.\r\n]{1,64}?(?=[ \t]*(?:[:=]|is\b)))?"
    r"""[*"']{0,2}[ \t]*+(?:(?:is|was|of|being|like)\b|[:=,#|])?[ \t]*+"""
    r"""(?:(?:such as|which is)[ \t]++)?[*"'`]{0,2}[ \t]*+"""
    r"(?P<value>(?=[\w-]{0,95}\d)[\w]+(?:-[\w]+)*)(?![\w-])", re.I,
)
# Match complete XML scalar pairs without parsing external references or
# extending an opening tag across adjacent fields.
_XML = re.compile(
    rf"<(?P<tag>{_LOGIN}|{_CODE}|{_ACCOUNT}|(?:customer|employee|patient|device|unique)Id|"
    r"medicalRecordNumber|swiftBic|refreshToken|secretKey|httpCookie)>"
    r"(?P<value>[^<]+)</(?P=tag)>", re.I,
)
_UUID = re.compile(r"(?<!\w)[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}(?!\w)", re.I)
# Preserve a complete header as one reversible value. Otherwise the reply
# parser can misread the scheme left before a placeholder as a new password.
_AUTH = re.compile(r"\bauthorization[ \t]*[:=][ \t]*(?P<value>(?:bearer|basic)[ \t]+[^\s,;\"'\]}]+)", re.I)
_COOKIE = re.compile(
    r"\b(?:http[ _-]?|set-)?cookie\b[*]{0,2}[ \t]*+(?:[:=,]|(?:is|to|like|named|used is)\b)?[*]{0,2}[ \t]*+"
    r'(?P<value>[\w.-]+=(?:"[^"\r\n]*"|[^\s;|\x60]+)'
    r'(?:;[ \t]*+(?:expires=[^;\r\n]{1,48}?GMT|[\w.-]+=(?:"[^"\r\n]*"|[^\s;|\x60]+)'
    r'|secure\b|httponly\b|partitioned\b))*)', re.I,
)


def spans(text):
    """Yield source offsets. The caller handles duplicates and bounded repeats."""
    for match in _UUID.finditer(text):
        yield match.span()
    for pattern in (_COOKIE, _XML):
        for match in pattern.finditer(text):
            if len(match["value"]) > 512:
                raise GatewayError(422, "unverified_protected_value")
            if match["value"].strip():
                yield match.span("value")
    for pattern in (_NUMBER, _PURPOSE_CODE, _PHRASE_LINE, _REVERSE, _VERIFY, _HANDLE, _BANK_CODE, _SWIFT, _IDENTIFIER, _AUTH):
        for match in pattern.finditer(text):
            yield match.span("value")
    for match in _BEFORE_LABEL.finditer(text):
        yield match.span("value")
    for match in _WRAPPED.finditer(text):
        yield match.span(match.lastgroup)
    for match in _ASSIGNED.finditer(text):
        start, end = match.span(match.lastgroup)
        if match.lastgroup == "bare" and end > start + 1 and text[end - 1] == ".":
            end -= 1
        yield start, end
    for match in _IMPLICIT.finditer(text):
        value = match["value"].removesuffix(".")
        if any(c.isdigit() or c in "_@#$%&*" for c in value) or "." in value:
            start = match.start("value")
            yield start, start + len(value)
