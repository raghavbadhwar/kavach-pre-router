"""English privacy cues from at most eight neighbouring tokens on each side."""
import io
import re
from zlib import crc32

from .context_detector import _TOKEN

_BUCKETS = (32768, 8192, 8192, 4096, 256, 32)
_WIDTHS = (16, 8, 8, 8, 4, 4)
EMBEDDINGS = tuple(zip(_BUCKETS, _WIDTHS))
DILATIONS = (1, 1, 2, 4)
_GROUP = re.compile(r"[A-Z]+|[a-z]+|[0-9]+")


def _shape(match):
    c = match[0][0]
    return ("9" if c.isdigit() else "A" if c.isupper() else "a") + str(min(8, len(match[0])))


def features(text, roles):
    """Share the exact word, affix, shape, occupation and spacing IDs with training."""
    previous = 0
    for m in _TOKEN.finditer(text):
        a, b = m.span()
        word = m[0].lower()
        shape = _GROUP.sub(_shape, m[0])
        modifier, noun = roles.get(word, (-8, -8))
        title = (min(15, max(0, modifier + 8)) << 4) | min(15, max(0, noun + 8))
        gap = text[previous:a]
        flags = ((previous == 0) | (bool(gap) << 1) | (("\n" in gap) << 2)
                 | ((b == len(text)) << 3) | (text[b:b+1].isspace() << 4))
        previous = b
        yield (a, b), (crc32(word.encode()) & 32767, crc32(word[:3].encode()) & 8191,
                       crc32(word[-3:].encode()) & 8191, crc32(shape.encode()) & 4095, title, flags)


class WindowTagger:
    """Add spans to the compact detector without overriding existing decisions."""

    def __init__(self, verified_bytes):
        import numpy as np

        self.np = np
        with np.load(io.BytesIO(verified_bytes), allow_pickle=False) as data:
            def weight(name):
                key = name + ".weight"
                return data[key].astype(np.float32) * data[key + ".scale"]

            self.embeddings = [weight(f"emb.{i}") for i in range(len(EMBEDDINGS))]
            self.layers = [(weight(f"layers.{i}").T.copy(), data[f"layers.{i}.bias"]) for i in range(len(DILATIONS))]
            self.output = weight("out").T.copy(), data["out.bias"]

    def _project(self, rows, matrix):
        # Short tiles avoid starting a second CPU pool alongside the ONNX
        # session for larger records. No process-wide BLAS changes.
        if len(rows) <= 96:
            return rows @ matrix
        out = self.np.empty((len(rows), matrix.shape[1]), dtype=rows.dtype)
        for i in range(0, len(rows), 96):
            self.np.matmul(rows[i:i+96], matrix, out=out[i:i+96])
        return out

    def _scores(self, ids):
        np = self.np
        rows = np.asarray(ids)
        h = np.concatenate([table[rows[:, i]] for i, table in enumerate(self.embeddings)], axis=1)
        for (matrix, bias), d in zip(self.layers, DILATIONS):
            # Each token sees one left and one right neighbour at distance d.
            pad = np.zeros((len(h) + 2*d, h.shape[1]), dtype=h.dtype)
            pad[d:-d] = h
            context = np.concatenate((pad[:-2*d], h, pad[2*d:]), axis=1)
            h += np.maximum(0, self._project(context, matrix) + bias)
        logits = self._project(h, self.output[0]) + self.output[1]
        if not np.isfinite(logits).all():
            raise ValueError("Invalid local predictions")
        exp = np.exp(logits - logits.max(axis=1, keepdims=True))
        return (1 - exp[:, 0] / exp.sum(axis=1)).tolist()

    def spans(self, text, roles):
        rows = list(features(text, roles))
        if not rows:
            return
        offsets, ids = zip(*rows)
        # A short command cannot contain a single full receptive field.
        # Demand stronger evidence before adding a span in that case.
        minimum = 0.975 if len(rows) <= 2 * sum(DILATIONS) else 0.25
        pending = None
        for (a, b), score in zip(offsets, self._scores(ids), strict=True):
            if score < minimum:
                continue
            word = text[a:b]
            if not any(map(str.isalnum, word)):
                continue
            # Missing neighbours next to a placeholder and small operational
            # quantities are unreliable evidence. Dedicated rules still run.
            if score < 0.98 and (word.isdigit() and len(word) <= 3 or _INTERVAL.fullmatch(word)
                                 or " " * 16 in text[max(0, a-24):a] or " " * 16 in text[b:b+24]):
                continue
            if pending:
                if not text[pending[1]:a].strip(" \t"):
                    a = pending[0]
                else:
                    yield pending
            pending = (a, b)
        if pending:
            yield pending


_INTERVAL = re.compile(r"seconds?|minutes?|hours?|days?|weeks?|months?|years?", re.I)
