"""Bounded English phone and Social Security number surfaces in source offsets."""

from ipaddress import IPv6Address
import re

# Accept synthetic and invalid allocations too. Masking must not depend on whether
# a number is currently assigned. Keep separators horizontal and runs bounded.
_SPACE = r" \t\u00a0\u2009\u202f"
_SEP = rf"[{_SPACE}.\u2010-\u2015-]"
_GAP = rf"{_SEP}{{0,3}}+"
_EXT = rf"(?:[{_SPACE}]{{0,3}}(?:ext(?:ension)?\.?|x|#)[:. ]{{0,3}}\d{{1,8}})?"
_PHONE = re.compile(
    rf"(?<!\w)(?:"
    rf"(?:\+|00(?=\d{{1,3}}{_SEP}))[{_SPACE}]{{0,2}}\d(?:[(){_SPACE}.\u2010-\u2015-]{{0,5}}+\d){{7,15}}"
    rf"|(?:1{_GAP})?(?:\(\d{{3}}\)|\d{{3}}){_GAP}\d{{3}}{_GAP}\d{{4}}"
    rf"|(?:\(\d{{2,3}}\)|\d{{3}}){_GAP}\d{{4}}{_GAP}\d{{4}}"
    rf"|0\d{{1,4}}{_SEP}\d{{3,4}}{_SEP}\d{{3,5}}"
    rf"|0\d{{3,4}}{_SEP}\d{{6}}"
    rf"|0\d{{9,10}}"
    rf"|\d{{5}}{_SEP}\d{{5}}"
    rf"){_EXT}(?!\w)", re.IGNORECASE,
)
# Short local numbers need explicit context to avoid matching ordinary references.
_LOCAL = re.compile(
    rf"\b(?:tel(?:ephone)?|mobile|cell|phone|fax|call|text|contact|dial)"
    rf"(?: {{1,4}}(?:me|us|at|on|number|no\.?|is)){{0,3}}[ :=#\t]{{1,5}}"
    rf"(?P<number>\d{{3}}{_GAP}\d{{4}}{_EXT})(?!\w)", re.IGNORECASE,
)
_SSN = re.compile(rf"(?<!\w)\d{{3}}{_GAP}\d{{2}}{_GAP}\d{{4}}(?!\w)")


# Require a field cue. Bare five-digit references and color words are common
# in ordinary instructions and are insufficient evidence on their own.
_PROFILE = re.compile(
    r"\b(?:zip(?:[ -]?code)?|postal[ -]?code|post[ -]?code)\b\*{0,2}[ \t]*+(?:is\b|of\b|[:=#])?\*{0,2}[ \t]*+"
    r"(?P<postal>[0-9]{5}(?:-[0-9]{4})?|[A-Z]\d[A-Z][ -]?\d[A-Z]\d|[A-Z]{1,2}\d[\dA-Z]? ?\d[A-Z]{2})(?!\w)"
    r"|\b(?:eye colou?r|colou?r of (?:my|your|their|his|her) eyes)\b[ \t]*(?:is\b|[:=])?[ \t]*"
    r"(?P<eyes>(?:(?:light|dark)[ -])?(?:brown|blue|hazel|green|gr[ae]y|amber|black|violet))\b"
    r"|\b(?:height|stature)\b[ \t]*(?:is\b|of\b|[:=])?[ \t]*"
    r"(?P<height>\d{1,2}[ \t]*(?:feet|ft|['′])[ \t]*\d{1,2}[ \t]*(?:(?:inches|in)\b|[\"″])"
    r"|\d{1,3}(?:\.\d{1,2})?[ \t]*(?:cm|m|inches|feet|ft|centimet(?:er|re)s)\b)",
    re.I,
)


_IPV6 = re.compile(r"(?<![\w:])(?:[a-f0-9]{0,4}:){2,8}[a-f0-9:.]{0,19}(?![\w:])", re.I)
_TRANSFER_URL = re.compile(r"""\b(?:s?ftp|ftps)://[^\s<>"'`]+""", re.I)
_COORDINATES = re.compile(
    r"(?<![\w.])[+-]?\d{1,2}\.\d{3,12}(?:[ \t]*[NS])?[ \t]*,[ \t]*"
    r"[+-]?\d{1,3}\.\d{3,12}(?:[ \t]*[EW])?(?!\w)"
    r"|\blatitude:[ \t]*[+-]?\d{1,2}\.\d{2,12},[ \t]*longitude:[ \t]*[+-]?\d{1,3}\.\d{2,12}(?!\w)"
    r"|\[[ \t]*[+-]?\d{1,2}\.\d{2,12},[ \t]*[+-]?\d{1,3}\.\d{2,12}[ \t]*\]", re.I,
)
_GPS = re.compile(
    r"\b(?:coordinates?|gps)[ :\t]+(?P<point>[+-]?\d{1,2}\.\d{3,12}[ \t]+[+-]?\d{1,3}\.\d{3,12})(?!\w)", re.I,
)
_BLOOD = re.compile(
    r"\bblood[ _-]?(?:group|type)\b[ \t]*+(?:of\b|is\b|[:=,])?[ \t]*+(?:such as )?"
    r"(?P<value>(?:AB|[ABO])[ \t]*(?:positive|negative|[+−-]))(?!\w)", re.I,
)


def spans(text):
    """Yield half-open ranges for the gateway's shared overlap merger."""
    for match in _IPV6.finditer(text):
        address = match[0].rstrip(".")
        try:
            IPv6Address(address)
        except ValueError:
            continue
        yield match.start(), match.start() + len(address)
    for match in _TRANSFER_URL.finditer(text):
        yield match.span()
    for match in _GPS.finditer(text):
        yield match.span("point")
    for match in _COORDINATES.finditer(text):
        a, b = match.span()
        if a and text[a - 1] == "(" and text[b:b + 1] == ")":
            a, b = a - 1, b + 1
        yield a, b
    for match in _BLOOD.finditer(text):
        yield match.span("value")
    for match in _PROFILE.finditer(text):
        yield match.span(match.lastgroup)
    for pattern in (_PHONE, _SSN):
        for match in pattern.finditer(text):
            yield match.span()
    for match in _LOCAL.finditer(text):
        yield match.span("number")
