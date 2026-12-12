"""English token classifier with integer weights and a bounded context window."""
import re
from zlib import crc32

from ._verified_phrases import PHRASES

SIZE = 1 << 20
_TOKEN = re.compile(r"\w+(?:['’_-]\w+)*|[^\w\s]")
_SHAPE = re.compile(r"[A-Z]+|[a-z]+|\d+")


def _shape(match):
    c = match[0][0]
    return ("D" if c.isdigit() else "A" if c.isupper() else "a") + str(min(6, len(match[0])))


def features(text):
    tokens = list(_TOKEN.finditer(text))
    words = ["^", "^", *(m[0].lower() for m in tokens), "$", "$"]
    shapes = ["^", "^", *(_SHAPE.sub(_shape, m[0]) for m in tokens), "$", "$"]
    for i, m in enumerate(tokens, 2):
        u, v, word, w, x = words[i-2:i+3]
        a, b, shape, c, d = shapes[i-2:i+3]
        values = ("bias", word, word[:3], word[-3:], u, v, w, x, u+" "+v, w+" "+x,
                  v+" "+word, word+" "+w, shape, b, c, b+shape, shape+c, a+b, c+d,
                  v+shape, shape+w, v+w, str(min(len(word), 25)))
        yield m.span(), tuple(crc32(value.encode(), j) & (SIZE-1) for j, value in enumerate(values))


_PHRASE = re.compile(r"\b(?:" + "|".join(map(re.escape, sorted(PHRASES, key=lambda p: (-len(p), p)))) + r")\b", re.I)


def verify_phrases(text, uncertain):
    """Require both local classifier evidence and an independent phrase match."""
    if uncertain:
        for match in _PHRASE.finditer(text):
            cutoff = -192 if " " in match[0] else -64
            if any(uncertain.get(i, -193) >= cutoff for i in range(*match.span())):
                yield match.span()


def spans(text, weights, threshold=-128):
    """Join contiguous private tokens, including intervening horizontal spaces."""
    pending = None
    uncertain = {}
    for (a, b), row in features(text):
        # Small counts in business tasks are easily confused with ages.
        # Specific age, PIN and CVV rules continue to run independently.
        token = text[a:b]
        minimum = threshold
        if token.isdigit() and len(token) < 4:
            minimum = 320
        elif token.isalpha() or token.replace("-", "").isalpha():
            # A blanked placeholder removes the lexical context used in training.
            blanked = " " * 16 in text[max(0, a-24):a] or " " * 16 in text[b:b+24]
            minimum = 256 if token.islower() or blanked else 96
        elif "_" in token and token.islower() and not any(c.isdigit() for c in token):
            minimum = 192
        score = sum(weights[i] for i in row)
        if token.isalpha() and -192 <= score < minimum:
            uncertain[a] = score
        if score < minimum:
            continue
        if not any(c.isalnum() for c in text[a:b]):
            continue
        if pending and not text[pending[1]:a].strip(" \t"):
            pending = pending[0], b
        else:
            if pending:
                yield pending
            pending = a, b
    if pending:
        yield pending
    yield from verify_phrases(text, uncertain)
