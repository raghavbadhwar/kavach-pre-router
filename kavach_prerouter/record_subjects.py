"""Recognize explicit ownership and record references inside an operative dossier."""

import re


# Distinct labels for the same type of principal share an identity namespace.
# An account ID and a customer's name can both describe one transaction.
KINDS = {
    "banking": {
        "person": ("borrower", "applicant", "customer", "client", "उधारकर्ता", "आवेदक", "ग्राहक"),
        "account": ("account", "खाता", "खाते"),
        "loan": ("loan", "ऋण"),
    },
    "legal": {
        "matter": ("case", "matter", "मामला", "मामले", "वाद"),
        "client": ("client", "मुवक्किल"),
    },
}
CATEGORY = {domain: {name: kind for kind, names in categories.items() for name in names}
            for domain, categories in KINDS.items()}
_LABEL = "|".join(sorted({name for groups in CATEGORY.values() for name in groups}, key=len, reverse=True))
_WORD_BOUNDARY = r"(?<![\w\u0900-\u0963])"
_ID = r"[\w\u0900-\u0963]+(?:[-/][\w\u0900-\u0963]+)*"
NUMBERED = re.compile(
    _WORD_BOUNDARY + rf"(?P<label>{_LABEL})\s*(?:#\s*|(?:id|no\.?|number|संख्या|क्रमांक)(?:\s*[:=#-]\s*|\s+))"
    rf"(?P<identity>{_ID})", re.IGNORECASE,
)
# A name entered as an explicitly delimited subject is local evidence. Avoid
# treating the predicate in 'the borrower earns ...' as a person's name.
_NAME = r"[^\W\d_][\w\u0900-\u0963'-]*(?:\s+[^\W\d_][\w\u0900-\u0963'-]*){0,3}?"
_SUBJECT = _WORD_BOUNDARY + rf"(?P<label>{_LABEL})"
_END = r"(?=\s*[,;:।.]|$)"
NAMED_FOR = re.compile(
    _WORD_BOUNDARY + rf"for\s+(?:the\s+)?(?P<label>{_LABEL})\s+(?P<identity>{_NAME})" + _END,
    re.IGNORECASE,
)
NAMED_FIELD = re.compile(_SUBJECT + rf"\s*[:=]\s*(?P<identity>{_NAME})" + _END, re.IGNORECASE)
NAMED_OWNER = re.compile(
    _SUBJECT + rf"\s+(?P<identity>{_NAME})(?:['’]s(?=\s)|\s+(?:के लिए|की ओर से|की|का|के)(?=[\s,:।]))",
    re.IGNORECASE,
)


def identities(segment, domain):
    labels = CATEGORY.get(domain)
    if not labels:
        return
    for kind, pattern in (("id", NUMBERED), ("name", NAMED_FOR), ("name", NAMED_FIELD), ("name", NAMED_OWNER)):
        for match in pattern.finditer(segment):
            label = match["label"].casefold()
            if label in labels:
                # Names and assigned identifiers can refer to the same person.
                yield (labels[label], kind), " ".join(match["identity"].casefold().split())
