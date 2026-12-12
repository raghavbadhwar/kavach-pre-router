"""English token classifier with integer weights and a bounded context window."""
import re
from zlib import crc32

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


def spans(text, weights, threshold=-128):
    """Join contiguous private tokens, including intervening horizontal spaces."""
    pending = None
    for (a, b), row in features(text):
        # Small counts in business tasks are easily confused with ages.
        # Specific age, PIN and CVV rules continue to run independently.
        token = text[a:b]
        minimum = threshold
        if token.isdigit() and len(token) < 4:
            minimum = 320
        elif token.isalpha():
            # A blanked placeholder removes the lexical context used in training.
            blanked = " " * 16 in text[max(0, a-24):a] or " " * 16 in text[b:b+24]
            minimum = 256 if token.islower() or blanked else 96
        elif "_" in token and token.islower() and not any(c.isdigit() for c in token):
            minimum = 192
        if sum(weights[i] for i in row) < minimum:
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
