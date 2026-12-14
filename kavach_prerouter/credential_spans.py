"""Additional English credential cues for reversible masking and reply checks."""

import re

from .errors import GatewayError

# Preserve separators in the value. Masking separate groups can expose the
# length and leave the last group visible when a detector stops at a space.
_CODE = (r"(?:pin|otp|(?:(?:credit[ _-]?)?card[ _-]?)?(?:cvv2?|cvc2?)|ccv|passcode|one[ _-]?time[ _-]?(?:code|password|pin)|"
         r"(?:access|security|verification|authentication|confirmation|recovery|backup|2fa|mfa)[ _-]?code)")
_ACCOUNT = (r"(?:(?:account|acct|a/c|card|routing|aba|iban)"
            r"(?:[ _-]?(?:number|no|id|code))?|sort[ _-]?code)")
_LOGIN = (r"(?:user[ _-]?(?:name|id)|login[ _-]?(?:name|id)|screen[ _-]?name|"
          r"handle|password|passwd|passphrase|pwd|access[ _-]?(?:key|code)|api[ _-]?key|client[ _-]?secret|"
          r"(?:access|auth|session|csrf|xsrf|jwt)[ _-]?token|session[ _-]?(?:id|key|cookie))")
_GAP = r"""["']?[ \t]*(?:(?:is|was|equals|ending (?:in|with))\b[ \t]*)?(?:[:=#–—-][ \t]*)?["'\x60]?"""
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
    rf"(?<!\w)(?P<value>{_DIGITS})[ \t]+(?:is|as)[ \t]+"
    r"(?:(?:your|my|the|new|temporary|access)[ \t]+){0,3}"
    rf"(?:{_CODE}|{_ACCOUNT})\b", re.I,
)
_VERIFY = re.compile(
    r"\b(?:enter|use|type)[ \t]+(?P<value>\d(?:[ -]?\d){3,7})[ \t]+"
    r"to[ \t]+(?:verify|authenticate|sign in|log in|login|unlock)\b", re.I,
)
# Keep field decorations outside the value. A code may be introduced by
# a qualifier even when the field itself is plain prose.
_CODE_FIELD = re.compile(
    rf"\b{_CODE}\b(?:[ _-]+(?:code|number|value))?[*`]{{0,2}}[ \t]*+"
    r"(?:,?[ \t]*+(?:provided|supplied|assigned|given|which|that)[ \t]+)?(?:is\b|was\b|[:=|])"
    r"[ *`\t]*+(?P<value>\d{3,8})\b", re.I,
)
# A short code is sensitive in a list of banking identifiers or next to
# payment authentication instructions, not merely because it is numeric.
_BANK_LIST = re.compile(
    r"\b[A-Z]{6}[A-Z0-9]{2}(?:[A-Z0-9]{3})?[,;][ \t]*"
    r"(?P<value>\d{3,4})(?=[,;][ \t]*\d{4,8}\b)", re.ASCII,
)
_CARD_AUTH = re.compile(
    r"\b\d{13,19}\b[^.!?;\r\n]{0,64}?\b(?:secure(?:d)? with|protect(?:ed)? with|enter|use|utilize)"
    r"[ \t]+(?:(?:a|the|your)[ \t]+)?(?P<value>\d{3,6})"
    r"(?=$|[.,!?;](?!\d)|[ \t]+(?:for|to) (?:confirm(?:ation)?|verify|verification|authenticate|authentication)\b)", re.I,
)
_CODE_SUFFIX = re.compile(
    r"\b(?P<value>\d{3,8})\b(?=[ \t]+(?:code to (?:connect|access|unlock|log in|verify)|"
    r"is (?:required |needed )?to (?:verify|authenticate|sign in)|on (?:your|the) card)\b)", re.I,
)
# Card security digits often follow a card number without a separate label.
# Keep the association local. Never treat arbitrary nearby quantities as CVVs.
_CARD_PREFIX = re.compile(
    r"\b(?P<value>\d{3,4})[ \t]+(?:of|for|on)[ \t]+(?:card[ \t]+)?(?=(?:\d[ -]?){12,18}\d\b)", re.I,
)
_CARD_SUFFIX = re.compile(
    r"(?<!\d)(?:\d[ -]?){12,18}\d\b[,.:]?[ \t]+"
    r"(?:(?:issued by [a-z -]{2,24} and|(?:along )?with|and(?: (?:the|its|your))?|is|was|having|&|code|ending (?:with|in))[ \t]+)?"
    r"(?P<value>\d{3,4})\b(?![.,]\d|[ \t]+(?:units?|days?|items?|boxes|orders?)\b)", re.I,
)

# A code can appear as the first entry in a list or a card security example.
# Require the example to end at punctuation or the next field.
_CODE_EXAMPLE = re.compile(
    r"\b(?:card (?:security|verification|safety)\b[^.!?;\r\n]{0,48}\b(?:like|including|such as)|"
    r"(?:share|expose|send|disclose) (?:(?:your|my|their) )?(?:personal|private|sensitive)) "
    r"(?P<value>\d{3,4})(?=$|[.!?,;](?!\d))", re.I,
)
# A standalone line may contain just the access value. Include the final
# symbol in that case, while leaving punctuation in normal prose alone.
_ACCESS_LINE = re.compile(
    r"^[ \t]*+(?P<value>[A-Za-z][A-Za-z0-9_]{5,48}[0-9]{2}[!$%#@*]++)(?=[ \t]*+\r?$)", re.M,
)

# A direct assignment can be entirely alphabetic. In ordinary prose require
# stronger evidence so that instructions like "password requirements" survive.
_ASSIGNED = re.compile(
    rf"""\b{_LOGIN}\b\*{{0,2}}(?:[ \t]+(?:for|on)[ \t]+[^:.\r\n]{{1,64}}?)?["']?[ \t]*"""
    r"""(?:[:=—–]|\|(?=[ \t]*+[^\s|]{0,255}[\d!#@$_+])|\b(?:is|was|to)\b|(?<=[ \t])(?=["'\x60]))[ \t]*"""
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
# Inverted prose may include a device or service between the article
# and the label. Require a value cue to avoid questions about passwords.
_INVERTED = re.compile(
    r"""(?<!\S)(?P<value>[^\s,;"']{1,512})[ \t]+(?:is|was)[ \t]+"""
    r"(?:(?:the|my|our|your)[ \t]+)?(?:[\w-]+[ \t]+){0,3}"
    r"(?:password|passphrase|passwd|pwd|api[ _-]?key|access[ _-]?token)\b", re.I,
)
_WRAPPED = re.compile(
    rf"\b(?:{_LOGIN}|{_CODE})\b[ \t]*(?:(?:is|was|to)\b|[:=])?[ \t]*"
    r"(?:“(?P<double>[^”\r\n]{1,512})”|‘(?P<single>[^’\r\n]{1,512})’|"
    r"\((?P<paren>[^()\r\n]{1,512})\))", re.I,
)
# Descriptions can separate a password from its value. Require letters
# with an additional character class and stay within one sentence.
_REFERRED_SECRET = re.compile(
    r"""\b(?:password|passcode|passphrase)\b[^.!?;\r\n]{0,64}?\bit (?:is|was)[ \t]++"""
    r"""(?P<value>(?=[^\s,;"']{0,255}[a-z])[^\s,;"']{3,256})(?![^\s,;"'])""", re.I,
)
_IMPLICIT = re.compile(
    rf"""\b(?:{_LOGIN}s?|user|log[ \t]+in[ \t]+as|signed[ \t]+in[ \t]+as)\b,?[ \t]++"""
    r"(?:(?:such as|like|of|provided is)[ \t]++)?"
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
# Sign-in instructions can give a username and an unlabeled password.
# Limit the pair to a single clause. Keep ordinary "using X and Y"
# comparisons outside the scope of this rule.
_LOGIN_PAIR = re.compile(
    r"\b(?:log(?:ging)?|sign(?:ing)?)[ -]?in(?:to)?\b[^;!?\r\n]{0,96}?"
    r"\b(?:using|with) (?:your )?(?P<user>[\w.@+-]{3,128}) and "
    r"(?P<secret>[^\s,;]{6,128})(?![^\s,;])", re.I,
)
# A direct request for a secret may omit the label entirely. Require
# irregular case runs rather than matching ordinary camel-case products.
_MIXED = re.compile(r"(?<!\w)[A-Za-z_]{10,64}(?!\w)")
_PRIVATE_CUE = re.compile(
    r"\b(?:secure|authenticate|authentication|pass(?:word|phrase)|credentials?|"
    r"verify your identity|validate your identity|attach your|using your|sign in|log in|unlock)\b", re.I,
)
_CAMEL = re.compile(r"[a-z]*(?:[A-Z][a-z]+)+")
_CODE_ACTION = re.compile(
    r"\b(?:confirm|enter|provide|verify) (?:the |your )?(?P<value>\d{3,4})"
    r"(?= (?:for|to verify|to confirm) (?:the |your |recent |pending ){0,3}(?:transaction|payment|transfer)s?\b)", re.I,
)
_INFORMATION_LIST = re.compile(
    r"\b(?:data|information|details|identifiers) "
    r"(?:like|such as|including) (?P<value>\d{3,4})(?= (?:or|and) \d(?:[ -]?\d){6,})", re.I,
)


def irregular_words(text):
    """Candidate shapes only. The caller decides whether context warrants masking."""
    for match in _MIXED.finditer(text):
        word = match[0]
        if word.islower() or word.isupper():
            continue
        upper = [c.isupper() for c in word if c.isalpha()]
        if (sum(upper) >= 3 and len(set(word.lower())) >= 6
                and sum(a != b for a, b in zip(upper, upper[1:])) >= 3):
            yield match


def _implicit_access(text):
    for match in _LOGIN_PAIR.finditer(text):
        secret = match["secret"].removesuffix(".")
        if "@" in match["user"] or any(c.isdigit() for c in secret) or (secret.isascii() and not (secret.islower() or secret.istitle())):
            yield match.span("user")
            yield match.start("secret"), match.start("secret") + len(secret)
    for match in irregular_words(text):
        if not _CAMEL.fullmatch(match[0]) and _PRIVATE_CUE.search(
                text, max(0, match.start() - 72), match.end() + 40):
            yield match.span()


# Preserve a complete header as one reversible value. Otherwise the reply
# parser can misread the scheme left before a placeholder as a new password.
_AUTH = re.compile(r"\bauthorization[ \t]*[:=][ \t]*(?P<value>(?:bearer|basic)[ \t]+[^\s,;\"'\]}]+)", re.I)
_COOKIE_DATA = r'(?:"[^"\r\n]*+"|[^\s;|\x60"]++)'
_ATTR = (rf'expires=[^;\r\n]{{1,48}}?GMT|(?:path|domain|max-age|samesite|priority)={_COOKIE_DATA}'
         r'|secure\b|httponly\b|partitioned\b')
_COOKIE = re.compile(
    r"\b(?:http[ _-]?|set-)?cookies?\b[*]{0,2}[ \t]*+(?:(?:value|identifier)[ \t]*)?"
    r"(?:[:=,]|(?:is|was|to|as|like|named|used is)\b)?[*]{0,2}[ \t]*+[\x60\x22']?"
    rf'(?P<value>[\w.-]++={_COOKIE_DATA}(?:;[ \t]*+(?:{_ATTR}|[\w.-]++={_COOKIE_DATA}))*+;?)', re.I,
)
# A prose example may precede or follow its cookie label.
_COOKIE_PROSE = re.compile(
    r"\bcookies?[, ]++(?:such as|for example|including)[, ]++"
    r"(?P<after>[\w.-]++=[\w./+%=-]++)|"
    r"(?<![\w.-])(?P<before>[\w.-]++=[\w./+%=-]++)(?=[ \t]++cookies?\b)", re.I,
)
# Parenthesized examples carry real assignments too. Leave enclosing
# punctuation and the following instructions outside the replacement.
_COOKIE_EXAMPLE = re.compile(
    r"\bcookies?\b[ \t]*+\([ \t]*+(?:(?:e\.g\.|for example|such as)[, ]++)?"
    r"""(?P<value>[\w.-]++=[^\s;()|`'"]++)\)""", re.I,
)
# Exported cookie records may omit the HTTP header entirely. Require either a
# session key or a cookie attribute. Do not consume unrelated settings.
_SESSION = re.compile(
    rf'(?<![\w.-])(?P<value>(?:(?P<key>[\w.-]++)={_COOKIE_DATA}|eyJ[\w-]++\.[\w-]++\.[\w-]++)'
    rf'(?P<attrs>(?:;[ \t]*+(?:{_ATTR}))*+);?)', re.I,
)
# Match compound cookie values separately so that an unrelated first
# column never conceals an independently recognizable session key.
_PIPE_COOKIE = re.compile(
    rf'(?<![\w.|-])(?P<value>[\w.-]++={_COOKIE_DATA}(?:\|[\w.-]++={_COOKIE_DATA})++'
    rf'(?:;[ \t]*+(?:{_ATTR}))++;?)', re.I,
)
# Signed tokens and analytics identifiers have stable wire formats,
# independent of the application's name for the cookie.
_COOKIE_ID = re.compile(
    r"[\w.-]++=[A-Za-z0-9_./+-]{80,}+|"
    r"(?:[\w.-]++=)?eyJ[\w-]{8,}+\.[\w-]{3,}+\.[\w-]{8,}+|"
    r"[\w.-]++=GA\d{1,2}\.\d{1,2}\.\d{6,12}\.\d{8,12}(?!\w)"
)
_SESSION_KEY = re.compile(
    r'(?:user[_.-]?)?session(?:[_.-]?(?:id|key|token|cookie))?|(?:csrf|xsrf|jwt|auth)[_.-]?token|'
    r'ab[_.-]test[_.-](?:variant|group)', re.I,
)


def spans(text):
    """Yield source offsets. The caller handles duplicates and bounded repeats."""
    yield from _implicit_access(text)
    for match in _UUID.finditer(text):
        yield match.span()
    for pattern in (_COOKIE, _COOKIE_PROSE, _COOKIE_EXAMPLE, _SESSION, _PIPE_COOKIE, _XML):
        if pattern is _PIPE_COOKIE and ("|" not in text or ";" not in text):
            continue
        if pattern is _SESSION and "=" not in text and ";" not in text and "eyJ" not in text:
            continue
        for match in pattern.finditer(text):
            if (pattern is _SESSION and not match["attrs"] and not _SESSION_KEY.fullmatch(match["key"] or "")
                    and not _COOKIE_ID.match(match["value"])):
                continue
            key = match.lastgroup if pattern is _COOKIE_PROSE else "value"
            if len(match[key]) > 512:
                raise GatewayError(422, "unverified_protected_value")
            if match[key].strip():
                yield match.span(key)
    for pattern in (_CODE_FIELD, _CODE_ACTION, _INFORMATION_LIST, _CODE_EXAMPLE, _ACCESS_LINE,
                    _BANK_LIST, _CARD_AUTH, _NUMBER, _PURPOSE_CODE, _PHRASE_LINE,
                    _REVERSE, _VERIFY, _CODE_SUFFIX,
                    _CARD_PREFIX, _CARD_SUFFIX, _HANDLE, _BANK_CODE, _SWIFT, _IDENTIFIER, _AUTH):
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
    for match in _INVERTED.finditer(text):
        if not match["value"].isalpha():
            yield match.span("value")
    for pattern in (_IMPLICIT, _REFERRED_SECRET):
        for match in pattern.finditer(text):
            value = match["value"].removesuffix(".")
            if any(c.isdigit() or c in "_@#$%&*" for c in value) or "." in value:
                start = match.start("value")
                yield start, start + len(value)
