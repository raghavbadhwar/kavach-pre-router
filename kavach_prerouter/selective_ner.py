"""Optional local second pass over suspected credentials in compact mode."""

import re

from .credential_spans import irregular_words
from .local_ner import MODELS, load_ner

_CUE = re.compile(
    r"\b(?:passwords?|passphrases?|log[ -]?in|sign[ -]?in|authentication|authenticate|"
    r"credentials?|security code|api[ _-]?key|cookies?|session[ _-]?id|passcode|pin|otp|"
    r"cvv2?|cvc2?|payments?|billing|debit|credit|cards?|bank|transactions?)\b", re.I)
_SHORT = re.compile(r"(?<![\w.])\d{3,4}(?!\w|\.\d)")


def _suspect(text, spans):
    visible = list(text)
    for start, end in spans:
        visible[start:end] = " " * (end - start)
    residual = "".join(visible)
    return bool(_SHORT.search(residual) and _CUE.search(text)) or any(irregular_words(residual))


def supplement(primary, directory):
    secondary = load_ner(directory, MODELS["gliner"])

    def detect(text):
        spans = tuple(primary(text))
        if not _suspect(text, spans):
            return spans
        return tuple(sorted(set(spans).union(secondary(text))))

    detect.source_context = True
    return detect
