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

    layers = getattr(primary, "layers", None)

    def detect(text):
        # New evidence may hide a cue for an unrelated field. Either residual
        # can request a second pass, but each model runs at most once.
        stages = layers(text) if layers else (tuple(primary(text)),)
        spans = stages[-1]
        if not any(_suspect(text, stage) for stage in stages):
            return spans
        return tuple(sorted(set(spans).union(secondary(text))))

    detect.source_context = True
    return detect
