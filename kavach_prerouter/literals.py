"""Case-independent, overlapping literal matches in original source coordinates."""
from .errors import GatewayError
from .structural_packs import MAX_PROTECTED_SPANS


def _fold(text):
    # Preserve the dotted and dotless I matches of the previous re.I rules.
    if text.isascii():
        return text.lower()
    return text.replace("İ", "i").replace("ı", "i").casefold()


def occurrences(text, terms):
    """Return (term, span) without putting private strings in the regex cache."""
    if not terms:
        return
    folded = _fold(text)
    offsets = None
    if len(folded) != len(text):
        offsets = [index for index, char in enumerate(text) for _ in _fold(char)]
    count = 0
    for term in terms:
        key = _fold(term)
        if not key:
            raise ValueError("Empty private term")
        start = folded.find(key)
        while start >= 0:
            count += 1
            if count > MAX_PROTECTED_SPANS:
                raise GatewayError(422, "too_many_protected_values")
            end = start + len(key)
            span = (start, end) if offsets is None else (offsets[start], offsets[end - 1] + 1)
            yield term, span
            start = folded.find(key, start + 1)
