"""Compact role detection. Scores compare job titles with ordinary work descriptions."""
import re

_WORD = re.compile(r"\b[a-zA-Z]{2,32}\b")
_PERSON = re.compile(
    r"\b(?:worked as|works? as|job title|assigned to|occupation|profession|"
    r"she is|he is|i am|i'm|they are|your|his|her|our|their|dear|sincerely|regards|employed|"
    r"sign[- ]off by|prepared by|supervised by|in my position as|reports? to|contact the)"
    r"\b[ :*,\t=-]*(?:(?:an?|the|new|of|is) )?\Z", re.I,
)
_OCCUPATION = re.compile(
    r"\b(?:worked as|works? as|job title|occupation|profession|employed as)"
    r"\b[ :*,\t=-]*(?:(?:an?|the|is) )?\Z", re.I,
)
_PUBLIC = re.compile(
    r"\b(?:hire|recruit|hiring|seeking|looking for|add|install|upgrade|update|run|start|launch|"
    r"open|download|replace|configure|create) +(?:(?:an?|the|new) +)?\Z", re.I,
)
# Common machine names and control words are poor evidence of a person's role.
_AMBIGUOUS = frozenset("tender processor handler driver runner mixer builder loader editor agent "
                       "operator checker maker setter wrapper assistant cleaner controller server "
                       "printer compiler tester browser burner installer helper identifier provider issuer tier changer ssn".split())
_STOP = frozenset("and the who our her his she their for are with you please contact dear this that hello hi thank new "
                  "from about was has have your work its not may use would job title role".split())


def spans(text, model):
    """Consider up to six adjoining words. Never combine text across fields."""
    words = list(_WORD.finditer(text))
    for i, word in enumerate(words):
        raw = word[0]
        head = raw.lower()
        terminal = model.get(head, (-8, -8))[1]
        if terminal < 3:
            continue
        start, end = word.span()
        score = terminal
        for j in range(i - 1, max(i - 6, -1), -1):
            prev = words[j]
            key = prev[0].lower()
            if text[prev.end():start] not in (" ", "-") or key in _STOP:
                break
            modifier = model.get(key, (-8, -8))[0]
            if modifier < 0 and not (raw.istitle() and prev[0].istitle()):
                break
            start = prev.start()
            score += min(3, max(0, modifier)) + int(prev[0].istitle())
        prefix = text[max(0, start - 60):start]
        if head in _AMBIGUOUS:
            # Device names also occur as job titles. Require explicit evidence
            # of an occupation before taking them as personal attributes.
            if _OCCUPATION.search(prefix):
                yield start, end
            continue
        if _PUBLIC.search(prefix):
            continue
        if _PERSON.search(prefix) or (start < word.start() and score >= 10):
            yield start, end
