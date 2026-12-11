"""Opt-in, offline English entity detection using pinned local ONNX assets."""

import hashlib
import re
from pathlib import Path

from .errors import GatewayError

MODEL_SHA256 = "caaee70a5518ec7f9e46e5308fcc9263a8c227703a9ce46cf61c69a552349648"
TOKENIZER_SHA256 = "343989712a36cd8b253efeaf8baf6a08b9d2583f78e395e83832e8ee9f8d8ee1"
MAX_CHARS = 65536
MAX_TOKENS = 8192
_WINDOW = 510
_STEP = 446
_WORD = re.compile(r"\w+(?:[.'’\-]\w+)*")


def _complete_spans(text, found):
    """Cover a whole name or handle when the model tags only some wordpieces."""
    if not found:
        return ()
    edges = {i for a, b in found for i in (a, b - 1)}
    words = {i: match.span() for match in _WORD.finditer(text)
             for i in range(*match.span()) if i in edges}
    merged = []
    for a, b in sorted(found):
        a = words.get(a, (a, b))[0]
        b = words.get(b - 1, (a, b))[1]
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return tuple(merged)


def _hold():
    return GatewayError(422, "local_ner_unavailable")


def _verified(path, expected):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("asset verification failed")
    return data


def load_ner(directory):
    """Load verified assets; return callable producing Python character spans.

    No download, dynamic code or fallback occurs. Fail closed when inference cannot
    process the complete input. Labels PER, ORG and LOC are treated as sensitive.
    """
    try:
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        directory = Path(directory)
        model = directory / "model_quantized.onnx"
        tokenizer_path = directory / "tokenizer.json"
        model_bytes = _verified(model, MODEL_SHA256)
        tokenizer_bytes = _verified(tokenizer_path, TOKENIZER_SHA256)
        tokenizer = Tokenizer.from_str(tokenizer_bytes.decode("utf-8"))
        tokenizer.no_truncation()
        tokenizer.no_padding()
        cls = tokenizer.token_to_id("[CLS]")
        sep = tokenizer.token_to_id("[SEP]")
        if (cls, sep) != (101, 102):
            raise ValueError("invalid tokenizer")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        session = ort.InferenceSession(model_bytes, sess_options=options, providers=["CPUExecutionProvider"])
        if {item.name for item in session.get_inputs()} != {"input_ids", "attention_mask", "token_type_ids"}:
            raise ValueError("invalid model inputs")
    except Exception:
        raise _hold() from None

    def detect(text):
        try:
            if not isinstance(text, str) or len(text) > MAX_CHARS:
                raise ValueError("invalid input")
            encoded = tokenizer.encode(text, add_special_tokens=False)
            ids, offsets = encoded.ids, encoded.offsets
            if len(ids) > MAX_TOKENS or len(ids) != len(offsets):
                raise ValueError("input exceeds model limit")
            if any(not 0 <= a < b <= len(text) for a, b in offsets):
                raise ValueError("invalid offsets")
            found = []
            for start in range(0, len(ids), _STEP):
                end = min(start + _WINDOW, len(ids))
                batch = np.asarray([[cls, *ids[start:end], sep]], dtype=np.int64)
                feeds = {"input_ids": batch, "attention_mask": np.ones_like(batch),
                         "token_type_ids": np.zeros_like(batch)}
                logits, = session.run(None, feeds)
                if logits.shape != (1, end - start + 2, 9) or not np.isfinite(logits).all():
                    raise ValueError("invalid model output")
                labels = np.argmax(logits[0, 1:-1], axis=-1)
                current = None
                for (a, b), label in zip(offsets[start:end], labels):
                    # 3..8 represent B/I-PER, ORG and LOC. Ignore MISC.
                    if 3 <= label <= 8:
                        if current is not None and label % 2 == 0 and a >= current[1]:
                            current = (current[0], b)
                        else:
                            if current is not None:
                                found.append(current)
                            current = (a, b)
                    elif current is not None:
                        found.append(current)
                        current = None
                if current is not None:
                    found.append(current)
                if end == len(ids):
                    break
            return _complete_spans(text, found)
        except Exception:
            raise _hold() from None

    return detect
