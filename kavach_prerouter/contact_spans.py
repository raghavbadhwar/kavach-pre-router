"""Bounded English phone and Social Security number surfaces in source offsets."""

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


def spans(text):
    """Yield half-open ranges for the gateway's shared overlap merger."""
    for pattern in (_PHONE, _SSN):
        for match in pattern.finditer(text):
            yield match.span()
    for match in _LOCAL.finditer(text):
        yield match.span("number")
