"""English GLiNER span detection for the verified small INT8 graph."""

from bisect import bisect_right
import math
import os
import re

from .local_ner import MAX_CHARS, MAX_TOKENS, _hold, _scheduled_counts

_LABELS = (
    "phone number", "email address", "credit card number", "address", "social security number",
    "date of birth", "bank account number", "password", "pin code", "ip address", "dollar amount",
    "passport number", "driver license number", "tax id", "api key", "access token", "secret key",
    "person", "organization", "username", "date", "city", "age", "vehicle identification number",
    "mac address", "gps coordinates",
)
_WORD = re.compile(r"\w+(?:[-_]\w+)*|\S")
_WIDTH = 12
_LOGIT = math.log(0.20 / 0.80)
_INPUTS = {"input_ids", "attention_mask", "words_mask", "text_lengths", "span_idx", "span_mask_int64"}


def _windows(offsets, budget):
    """Fit whole words and retain every possible 12-word span across boundaries."""
    start = 0
    for _ in range(32):
        end = bisect_right(offsets, offsets[start] + budget) - 1
        if end == len(offsets) - 1:
            yield start, end
            return
        if end - start < _WIDTH:
            break
        yield start, end
        start = end - _WIDTH + 1
    raise ValueError("input exceeds model window limits")


def _intra_threads():
    # A second CPU speeds up matrix products. Keep single-CPU deployments
    # and platforms without affinity information on the original settings.
    try:
        return 2 if len(os.sched_getaffinity(0)) >= 2 else 1
    except (AttributeError, OSError):
        return 1


def load(model_bytes, tokenizer_bytes):
    """The profile loader verifies both digests before calling this adapter."""
    try:
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        tokenizer = Tokenizer.from_str(tokenizer_bytes.decode("utf-8"))
        tokenizer.no_truncation()
        tokenizer.no_padding()
        prompt = [word for label in _LABELS for word in ("<<ENT>>", label)] + ["<<SEP>>"]
        encoded = tokenizer.encode(prompt, is_pretokenized=True).ids
        if encoded[0] != 1 or encoded[-2:] != [128002, 2] or encoded.count(128001) != len(_LABELS):
            raise ValueError("unexpected prompt encoding")
        prefix = encoded[:-1]
        options = ort.SessionOptions()
        options.intra_op_num_threads = _intra_threads()
        options.inter_op_num_threads = 1
        session = ort.InferenceSession(model_bytes, sess_options=options, providers=["CPUExecutionProvider"])
        if {item.name for item in session.get_inputs()} != _INPUTS:
            raise ValueError("unexpected graph inputs")
    except Exception:
        raise _hold() from None

    def detect(text):
        try:
            if not isinstance(text, str) or len(text) > MAX_CHARS:
                raise ValueError
            words = list(_WORD.finditer(text))
            if not words:
                return ()
            if len(words) > MAX_TOKENS:
                raise ValueError
            pieces = tokenizer.encode([w[0] for w in words], is_pretokenized=True, add_special_tokens=False)
            ids = pieces.ids
            if len(ids) > MAX_TOKENS or any(i in (128001, 128002) for i in ids):
                raise ValueError
            # Never let a normalized-away word shift every subsequent prediction.
            boundaries = []
            for pos, index in enumerate(pieces.word_ids):
                if index == len(boundaries):
                    boundaries.append(pos)
                elif not boundaries or index != len(boundaries) - 1:
                    raise ValueError
            if len(boundaries) != len(words):
                raise ValueError
            boundaries.append(len(ids))
            hits = []
            for start, end in _windows(boundaries, 512 - len(prefix) - 1):
                size = end - start
                inputs = np.array([prefix + ids[boundaries[start]:boundaries[end]] + [2]], dtype=np.int64)
                mask = np.zeros_like(inputs)
                positions = np.array(boundaries[start:end]) - boundaries[start] + len(prefix)
                mask[0, positions] = np.arange(1, size + 1)
                first = np.repeat(np.arange(size, dtype=np.int64), _WIDTH)
                last = first + np.tile(np.arange(_WIDTH, dtype=np.int64), size)
                logits, = session.run(None, {
                    "input_ids": inputs, "attention_mask": np.ones_like(inputs), "words_mask": mask,
                    "text_lengths": np.array([[size]], dtype=np.int64),
                    "span_idx": np.stack((first, last), axis=1)[None],
                    "span_mask_int64": (last < size).astype(np.int64)[None],
                })
                if logits.shape != (1, size, _WIDTH, len(_LABELS)) or not np.isfinite(logits).all():
                    raise ValueError
                for i, delta in np.argwhere(logits[0].max(axis=-1) > _LOGIT):
                    if i + delta < size:
                        hits.append((words[start + i].start(), words[start + i + delta].end()))
            # Preserve the union of competing predictions, including nested entities.
            merged = []
            for a, b in sorted(hits):
                if merged and a <= merged[-1][1]:
                    merged[-1] = merged[-1][0], max(merged[-1][1], b)
                else:
                    merged.append((a, b))
            return _scheduled_counts(text, merged)
        except Exception:
            raise _hold() from None

    # Preserve entity positions in checked replies. Blank gaps make the model
    # mistake ordinary neighboring words for the missing entity.
    detect.placeholder = "[MASK]"
    return detect
