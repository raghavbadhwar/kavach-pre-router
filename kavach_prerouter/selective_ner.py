"""Optional local second pass over suspected credentials in compact mode."""

import re

from .local_ner import MODELS, load_ner

_CUE = re.compile(
    r"\b(?:passwords?|passphrases?|log[ -]?in|sign[ -]?in|authentication|authenticate|"
    r"credentials?|security code|api[ _-]?key|cookies?|session[ _-]?id|passcode|pin|otp|"
    r"cvv2?|cvc2?|payments?|billing|debit|credit|cards?|bank|transactions?)\b", re.I)
_SHORT = re.compile(r"(?<![\w.])\d{3,4}(?!\w|\.\d)")
_MIXED = re.compile(r"(?<!\w)[A-Za-z_]{10,40}(?!\w)")


def _suspect(text, spans):
    visible = list(text)
    for start, end in spans:
        visible[start:end] = " " * (end - start)
    residual = "".join(visible)
    if _SHORT.search(residual) and _CUE.search(text):
        return True
    for match in _MIXED.finditer(residual):
        word = match[0]
        upper = [c.isupper() for c in word if c.isalpha()]
        if (sum(upper) >= 3 and len(set(word.casefold())) >= 6
                and sum(a != b for a, b in zip(upper, upper[1:])) >= 3):
            return True
    return False


def supplement(primary, directory):
    secondary = load_ner(directory, MODELS["gliner"])

    def detect(text):
        spans = tuple(primary(text))
        if not _suspect(text, spans):
            return spans
        return tuple(sorted(set(spans).union(secondary(text))))

    detect.source_context = True
    return detect
