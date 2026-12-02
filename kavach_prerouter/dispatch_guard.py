"""Recognize an explicit instruction to withhold an ambiguous identifier."""

import re

from .errors import GatewayError


_OPAQUE = re.compile(r"(?<![\w-])[A-Z][A-Z0-9]{2,19}-[A-Z0-9-]{2,23}[A-Z0-9](?![\w-])")
_AMBIGUITY = re.compile(
    r"\b(?:could|might|may)\s+be\b|\b(?:ambiguous|unclear|not\s+clear|not\s+sure)\b|"
    r"हो\s+सकता\s+है|स्पष्ट\s+नहीं|तय\s+नहीं",
    re.IGNORECASE,
)
_WITHHOLD = re.compile(
    r"\b(?:do\s+not|don't|never)\s+(?:forward|send|share|release)\b|"
    r"\b(?:hold|withhold)\b[^.!?।\n]{0,72}\b(?:until|pending)\b|"
    r"\bbefore\s+release\b|\brelease\s+से\s+पहले|"
    r"(?:पुष्टि|confirmation)[^.!?।\n]{0,24}तक"
    r"[^.!?।\n]{0,40}(?:रोकें|साझा\s+न\s+करें|share\s+मत\s+करो)",
    re.IGNORECASE,
)
_ADDITIONAL_WITHHOLD = re.compile(
    r"\b(?:hold|withhold|keep)\b[^.!?।\n]{0,72}\b(?:from|out\s+of)\s+"
    r"(?:external\s+)?(?:dispatch|distribution|release)\b|"
    r"\b(?:do\s+not|don’t|don't|never)\s+dispatch\b|"
    r"बाहरी\s+(?:प्रेषण|साझाकरण)\s+से\s+रोकें|"
    r"(?:बाहर\s+)?(?:न|मत)\s+भेजें|भेजने\s+से\s+रोकें",
    re.IGNORECASE,
)
_CONFIRMATION_HOLD = re.compile(
    r"(?:^|(?<=[.!?।;\r\n]))[ \t]*(?:please[ \t]+)?(?:"
    r"wait[ \t]+until[ \t]+[^.!?।;\r\n]{0,48}?\b(?:confirms?|verifies|determines?)[ \t]+"
    r"(?:(?:which|what)(?=[ \t]*(?:[.!?।;\r\n]|$))|"
    r"(?:which|what|the|its)[ \t]+(?:identity|type|label|classification)\b)|"
    r"keep[ \t]+(?:it|(?:this|the)[ \t]+(?:record|entry|note|document|file))[ \t]+local[ \t]+"
    r"(?:until[ \t]+[^.!?।;\r\n]{0,48}?\b(?:confirms?|verif(?:y|ies|ied))\b|"
    r"pending[ \t]+(?:confirmation|verification)\b))",
    re.IGNORECASE,
)
_IDENTITY_AMBIGUITY = re.compile(
    _AMBIGUITY.pattern
    + r"|\b(?:could|might|may)\s+(?:identify|refer\s+to|belong\s+to|represent)\b"
    r"|हो\s+सक(?:ती|ते)\s+ह(?:ै|ैं)",
    re.IGNORECASE,
)
_PRIVATE_IDENTITY = re.compile(
    r"\b(?:identifier|identification|id|badge|account\s+(?:holder|reference|number)|"
    r"private(?:[ \t]+[a-z][a-z-]{0,23}){0,2}[ \t]+(?:reference|key|code)|"
    r"(?:patient|payroll|beneficiary|customer|employee|member|applicant|cardholder)(?:['’]s)?"
    r"(?:[ \t]+[\w\u0900-\u097f]+){0,3}[ \t]+(?:token|key|reference|code|number)|"
    r"(?:identify|belong\s+to)\s+(?:(?:a|an|the)\s+)?"
    r"(?:depositor|patient|beneficiary|employee|member|applicant|cardholder))\b|"
    r"(?:पहचान|निजी|मरी[ज़ज]|रोगी|लाभार्थी|पेरोल|आईडी|खाताधारक)",
    re.IGNORECASE,
)
_CLAUSE_END = re.compile(r"[.!?।;\r\n]+")

REVIEW_HEADER = "x-kavach-privacy-review"


def check_review_request(values: list[str]) -> None:
    """Accept an explicit caller hold and reject malformed decisions."""
    if values:
        if len(values) != 1 or values[0].strip().lower() != "required":
            raise GatewayError(400, "invalid_privacy_review_header")
        raise GatewayError(422, "privacy_review_required")


def check_declared_hold(text: str) -> None:
    """Honor a hold on an uncertain identifier without trusting general directives."""
    if "-" not in text:
        return
    for identifier in _OPAQUE.finditer(text):
        start, end = max(0, identifier.start() - 120), identifier.end() + 240
        context = text[start:end]
        withholding = _WITHHOLD.search(context)
        if withholding and identifier[0][-1].isdigit() and _AMBIGUITY.search(context):
            raise GatewayError(422, "unverified_protected_value")
        # The wider grammar needs a private-identity clue in the ambiguity
        # clause. Ordinary shipment or process holds may use similar language.
        directive = withholding or _ADDITIONAL_WITHHOLD.search(context) or _CONFIRMATION_HOLD.search(text, start, end)
        if directive and any(
            _IDENTITY_AMBIGUITY.search(clause) and _PRIVATE_IDENTITY.search(clause)
            for clause in _CLAUSE_END.split(context)
        ):
            raise GatewayError(422, "unverified_protected_value")
