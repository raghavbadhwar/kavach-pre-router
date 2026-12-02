"""Recognize an explicit instruction to withhold an ambiguous identifier."""

import re

from .errors import GatewayError


_OPAQUE = re.compile(r"(?<![\w-])[A-Z][A-Z0-9]{2,19}-[A-Z0-9-]{2,23}[0-9](?![\w-])")
_AMBIGUITY = re.compile(
    r"\b(?:could|might|may)\s+be\b|\b(?:ambiguous|unclear|not\s+clear|not\s+sure)\b|"
    r"हो\s+सकता\s+है|स्पष्ट\s+नहीं|तय\s+नहीं",
    re.IGNORECASE,
)
_WITHHOLD = re.compile(
    r"\b(?:do\s+not|don't|never)\s+(?:forward|send|share|release)\b|"
    r"\b(?:hold|withhold)\b[^.!?।\n]{0,72}\b(?:until|pending)\b|"
    r"\b(?:before\s+release|release\s+से\s+पहले)\b|"
    r"(?:पुष्टि|confirmation)[^.!?।\n]{0,24}(?:तक|तक\s+[^.!?।\n]{0,16})"
    r"[^.!?।\n]{0,22}(?:रोकें|साझा\s+न\s+करें|share\s+मत\s+करो)",
    re.IGNORECASE,
)


def check_declared_hold(text: str) -> None:
    """Honor a hold on an uncertain identifier without trusting general directives."""
    for identifier in _OPAQUE.finditer(text):
        context = text[max(0, identifier.start() - 120):identifier.end() + 240]
        if _AMBIGUITY.search(context) and _WITHHOLD.search(context):
            raise GatewayError(422, "unverified_protected_value")
