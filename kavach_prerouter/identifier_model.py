"""Additional compact-profile identifier candidates. No token values are stored."""
import re

_TOKEN = re.compile(r"\w+(?:[.@/-]\w+)*")
_LABEL = re.compile(
    r"\b(?:account|customer|patient|student|employee|device|license|biometric|subscriber|card|"
    r"user|beneficiary|member|routing|tax|medical record|policy|serial|registration|passport|"
    r"identifier|credential|authentication|password|secret|access|token|pin|mrn|id|zip|postal)"
    r"(?:[ _-]?(?:number|id|code|key|no\.?|name))?[ \t]*(?:is\b|[:=#])?[ \t]*[\"'`]?\Z", re.I,
)


def candidates(text):
    for match in _TOKEN.finditer(text):
        word = match[0]
        if not 3 <= len(word) <= 96 or not any(c.isdigit() for c in word):
            continue
        start, end = match.span()
        prefix = text[max(0, start - 64):start]
        yield (start, end), (
            len(word), sum(c.isdigit() for c in word), sum(c.isupper() for c in word),
            sum(c.islower() for c in word), word[0].isdigit(), word[-1].isdigit(),
            word.count("-"), word.count("_"), word.count("."), word.count("/"), "@" in word,
            bool(_LABEL.search(prefix)), prefix.endswith(("$", "£", "₹", "€")), text[end:end+1] == "%",
        )


def spans(text):
    from ._identifier_weights import TREE
    from . import profile_spans
    yield from profile_spans.spans(text)
    for bounds, features in candidates(text):
        node = 0
        while node >= 0:
            feature, split, left, right = TREE[node]
            node = left if features[feature] <= split else right
        if node == -2:
            yield bounds
