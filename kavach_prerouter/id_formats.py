"""Supported presentations of declared identifiers, with original text offsets."""

import re

from maskflow_pack_india.patterns import validate_pan


SEPARATORS = " \u00a0-"
_SEPARATOR = f"[{SEPARATORS}]"
_REMOVE_SEPARATORS = str.maketrans("", "", SEPARATORS)
_PAN = rf"[A-Za-z]{{5}}{_SEPARATOR}?[0-9]{{4}}{_SEPARATOR}?[A-Za-z]"
_SERIAL_LEAD = rf"[A-Z]{{2,8}}{_SEPARATOR}?[0-9]{{3}}"
_SERIAL_TAIL = rf"(?:{_SEPARATOR}?[0-9]{{3}})"
_BANK = rf"[0-9](?:{_SEPARATOR}?[0-9]){{7,17}}"

# These are shapes to protect, never validation of a payment destination.
# Keep the complete grouped reference together, including its check digits.
_GROUP = rf"{_SEPARATOR}[A-Za-z0-9]{{4}}"
_INTERNATIONAL = (rf"[A-Za-z]{{2}}[0-9]{{2}}(?:[A-Za-z0-9]{{11,30}}|"
                  rf"(?:{_GROUP}){{2,7}}{_SEPARATOR}[A-Za-z0-9]{{1,4}})")
_PREFIXED = rf"(?:{_INTERNATIONAL}|[A-Za-z]{{1,2}}[0-9]{{8,18}})"

PAN = re.compile(_PAN)
SERIAL = re.compile(rf"{_SERIAL_LEAD}{_SERIAL_TAIL}{{1,3}}")
BANK = re.compile(_BANK)

# A changed presentation cannot start or end inside a larger reference.
_START = r"(?<![\w/-])(?<!\w\.)"
_END = r"(?![\w/-]|\.[\w])"
_PAN_SURFACE = re.compile(rf"{_START}{_PAN}{_END}")
_SERIAL_SURFACES = {digits: re.compile(rf"{_START}{_SERIAL_LEAD}{_SERIAL_TAIL}{{{digits // 3 - 1}}}{_END}")
                    for digits in (6, 9, 12)}
_BANK_START = re.compile(rf"{_START}(?:[0-9](?=[0-9{SEPARATORS}]{{7}})|[A-Za-z]{{1,2}}[0-9]{{2}})")
_BANK_END = re.compile(_END)
_PREFIXED_BANK = re.compile(_PREFIXED)
RAW_BANK = re.compile(rf"(?:{_PREFIXED}{_END}|[0-9]+(?:{_SEPARATOR}[0-9]+)*)")


def is_pan(value: str) -> bool:
    return PAN.fullmatch(value) is not None and validate_pan(_compact(value.upper())) is not None


def _compact(value: str) -> str:
    return value.translate(_REMOVE_SEPARATORS)


def is_bank(value: str) -> bool:
    if BANK.fullmatch(value):
        return True
    if not _PREFIXED_BANK.fullmatch(value):
        return False
    return not any(c in value for c in SEPARATORS) or 15 <= len(_compact(value)) <= 34


def alternate_spans(text: str, values):
    """Match only alternate surfaces of a value already present in the declarations."""
    pans, serials, accounts = set(), {}, set()
    for value in values:
        if _PREFIXED_BANK.fullmatch(value):
            accounts.add(_compact(value.upper()))
        if is_pan(value):
            pans.add(_compact(value.upper()))
        elif SERIAL.fullmatch(value):
            compact = _compact(value)
            digits = len(compact) - len(compact.rstrip("0123456789"))
            serials.setdefault(digits, set()).add(compact)
        elif BANK.fullmatch(value):
            accounts.add(_compact(value))

    if pans:
        for match in _PAN_SURFACE.finditer(text):
            if _compact(match[0].upper()) in pans:
                yield match.span()
    for digits, known in serials.items():
        for match in _SERIAL_SURFACES[digits].finditer(text):
            if _compact(match[0]) in known:
                yield match.span()

    if accounts:
        lengths = {len(number) for number in accounts}
        longest = max(lengths)
        for match in _BANK_START.finditer(text):
            start = match.start()
            reference = match[0].upper()
            end = match.end()
            while True:
                if len(reference) in lengths and reference in accounts and _BANK_END.match(text, end):
                    yield start, end
                if len(reference) >= longest or end == len(text):
                    break
                position = end + (text[end] in SEPARATORS)
                if position == len(text) or not text[position].isascii() or not text[position].isalnum():
                    break
                reference += text[position].upper()
                end = position + 1
