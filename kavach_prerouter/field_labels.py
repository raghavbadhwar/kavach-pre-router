"""Compose exact bilingual form labels without translating source narrative."""

import re
from itertools import product


MONTHLY = ("monthly", "मासिक")
PAYMENT = ("payment", "installment", "instalment", "emi", "किस्त", "भुगतान", "ईएमआई")
DATE = ("date", "तिथि", "तारीख", "दिनांक")
EVENT = ("appointment", "visit", "meeting", "मुलाकात", "भेंट", "बैठक")
FILING = ("filing", "submission", "दाखिला", "दाखिले")
DEADLINE = ("deadline", "अंतिम", "आखिरी")
EXISTING = ("current", "existing", "मौजूदा", "वर्तमान")
PROPOSED = ("proposed", "requested", "प्रस्तावित", "अनुरोधित")
GRAMMARS = {
    "banking": {
        "monthly_income": [(MONTHLY, ("income", "salary", "earnings", "आय", "आमदनी", "वेतन"))],
        "existing_payment": [(EXISTING, ("", *MONTHLY), PAYMENT)],
        "proposed_payment": [(PROPOSED, ("", *MONTHLY), PAYMENT)],
    },
    "legal": {
        "filing_date": [(FILING, ("", "की"), DATE)],
        "deadline_date": [(DEADLINE, DATE), (("response", "reply", "उत्तर", "जवाब"), ("", "की"), DEADLINE, DATE)],
    },
    "personal": {
        "appointment_date": [(EVENT, ("", "की"), DATE)],
        "start_time": [(("start", "starting", "आरंभ", "प्रारंभ", "शुरुआती"), ("time", "समय"))],
        "duration_minutes": [(EVENT, ("", "की"), ("duration", "length", "अवधि"))],
    },
}
LABEL = re.compile(r"[^:=：|\n]{1,96}?(?=[ \t]*[:=：])")


def _labels(fields):
    labels = {}
    for field, forms in fields.items():
        for slots in forms:
            for tokens in product(*slots):
                phrase = " ".join(token for token in tokens if token)
                if any(token.isascii() and token for token in tokens) and not phrase.isascii():
                    labels[phrase] = field
    return labels


LABELS = {domain: _labels(fields) for domain, fields in GRAMMARS.items()}


def assigned_role(segment, domain):
    # The caller supplies one clause. Require its entire label before the
    # assignment delimiter, so lexical components cannot combine across prose.
    if segment.isascii():
        return None
    match = LABEL.match(segment)
    if match:
        field = LABELS[domain].get(" ".join(match[0].casefold().split()))
        if field:
            return field, match
    return None
