"""Opt-in, offline English entity detection using pinned local ONNX assets."""

from dataclasses import dataclass
from functools import partial
import hashlib
import json
import os
import re
import zlib
from pathlib import Path

from .errors import GatewayError


@dataclass(frozen=True)
class Model:
    repository: str
    revision: str
    weights: str
    tokenizer: str
    classes: int
    first_private: int
    remote: str = "onnx/model_quantized.onnx"


MODELS = {
    "standard": Model("Xenova/bert-base-NER", "8e892123e8b7c2c0c2bd1dcb598b7d244c4e53aa",
                      "caaee70a5518ec7f9e46e5308fcc9263a8c227703a9ce46cf61c69a552349648",
                      "343989712a36cd8b253efeaf8baf6a08b9d2583f78e395e83832e8ee9f8d8ee1", 9, 3),
    "compact": Model("onnx-community/bert-small-pii-detection-ONNX", "6cb4e77c2b2c7f81e731b88cffa9b7a6fc675a4c",
                     "40e94266f077c088d3dda3e12fe7be8faa1cae862c3e3fe84b799439c509095a",
                     "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66", 49, 1),
    "gliner": Model("blinkwrite-ai/gliner-small-pii-onnx-int8", "0f079cbb338b2de74cda307fc10c93409daa1747",
                    "2ac41b218b8a87aaf06222fe6431e04b7b2cccb1acc41d1009696ce455014ef7",
                    "07d65756a669ff551b99568f8cf6e34a2937462816a15dd77d1c43ee78d2372c", 0, 0, "model.onnx"),
}
COMPACT_FILES = {
    "roles.json": "5e8d0909050c284a5c33902361c663510e8ebdb1613f182d1bc427de60efc31e",
    "context.bin": "7ef5bfe9b4457e95f785e103f1b4f93660da464e7aee4336185d0fa41bb2676f",
    "window.npz": "515318fbb0714eed368dea481f6ec2fff069c0bcef8952bbe4660022e487dcc8",
}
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


def identify(directory):
    """Bind the policy to one allowed pair before loading either model."""
    try:
        digest = hashlib.sha256((Path(directory) / "tokenizer.json").read_bytes()).hexdigest()
        return next(m for m in MODELS.values() if m.tokenizer == digest)
    except (OSError, TypeError, StopIteration):
        raise _hold() from None


def _intra_threads():
    # A second CPU speeds up matrix products. Keep single-CPU deployments
    # and platforms without affinity information on the original settings.
    try:
        return 2 if len(os.sched_getaffinity(0)) >= 2 else 1
    except (AttributeError, OSError):
        return 1


def load_ner(directory, profile=None):
    """Load verified assets; return callable producing Python character spans.

    No download, dynamic code or fallback occurs. Fail closed when inference cannot
    process the complete input. Each profile pins its model and tokenizer.
    """
    try:
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        directory = Path(directory)
        model = directory / "model_quantized.onnx"
        tokenizer_path = directory / "tokenizer.json"
        profile = profile or identify(directory)
        model_bytes = _verified(model, profile.weights)
        tokenizer_bytes = _verified(tokenizer_path, profile.tokenizer)
        if profile == MODELS["gliner"]:
            from .gliner_ner import load
            return load(model_bytes, tokenizer_bytes)
        if profile == MODELS["compact"]:
            from . import attribute_spans, context_detector, credential_verifier
            from . import financial_spans, identifier_model, role_detector, window_tagger

            assets = {name: _verified(Path(__file__).with_name(name), digest)
                      for name, digest in COMPACT_FILES.items()}
            roles = json.loads(assets["roles.json"])
            tagger = window_tagger.WindowTagger(assets["window.npz"])
            data = zlib.decompress(assets["context.bin"])
            if len(data) != 2 * context_detector.SIZE:
                raise ValueError("Invalid context table")
            weights = memoryview(np.frombuffer(data, dtype="<i2").astype("=i2", copy=False))
        tokenizer = Tokenizer.from_str(tokenizer_bytes.decode("utf-8"))
        tokenizer.no_truncation()
        tokenizer.no_padding()
        cls = tokenizer.token_to_id("[CLS]")
        sep = tokenizer.token_to_id("[SEP]")
        if (cls, sep) != (101, 102):
            raise ValueError("invalid tokenizer")
        options = ort.SessionOptions()
        options.intra_op_num_threads = _intra_threads() if profile == MODELS["compact"] else 1
        options.inter_op_num_threads = 1
        session = ort.InferenceSession(model_bytes, sess_options=options, providers=["CPUExecutionProvider"])
        if {item.name for item in session.get_inputs()} != {"input_ids", "attention_mask", "token_type_ids"}:
            raise ValueError("invalid model inputs")
    except Exception:
        raise _hold() from None

    def predictions(text, *, layered=False):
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
            # All windows are unpadded, single-segment inputs. Reuse only
            # their constant masks within this call, trimming the final window.
            shape = (1, min(_WINDOW, len(ids)) + 2)
            attention = np.ones(shape, dtype=np.int64)
            segments = np.zeros(shape, dtype=np.int64)
            for start in range(0, len(ids), _STEP):
                end = min(start + _WINDOW, len(ids))
                batch = np.asarray([[cls, *ids[start:end], sep]], dtype=np.int64)
                width = end - start + 2
                if width < shape[1]:
                    attention = attention[:, :width]
                    segments = segments[:, :width]
                feeds = {"input_ids": batch, "attention_mask": attention, "token_type_ids": segments}
                logits, = session.run(None, feeds)
                if logits.shape != (1, end - start + 2, profile.classes) or not np.isfinite(logits).all():
                    raise ValueError("invalid model output")
                labels = np.argmax(logits[0, 1:-1], axis=-1).tolist()
                current = None
                for (a, b), label in zip(offsets[start:end], labels):
                    # Standard ignores MISC. Compact protects all non-O tags.
                    if label >= profile.first_private:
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
            earlier = ()
            if profile == MODELS["compact"]:
                found.extend(identifier_model.spans(text))
                found.extend(financial_spans.spans(text))
                found.extend(credential_verifier.spans(text))
                found.extend(attribute_spans.spans(text))
                found.extend(role_detector.spans(text, roles))
                found.extend(context_detector.spans(text, weights))
                split = len(found)
                found.extend(tagger.spans(text, roles))
                # The hybrid selector also needs the pre-window residual.
                # Reuse this inference and only expand an extra set of offsets
                # when the additional classifier actually found something.
                if layered and len(found) > split:
                    earlier = (_scheduled_counts(text, _complete_spans(text, found[:split])),)
            return (*earlier, _scheduled_counts(text, _complete_spans(text, found)))
        except Exception:
            raise _hold() from None

    def detect(text):
        return predictions(text)[-1]

    detect.source_context = profile == MODELS["compact"]
    if detect.source_context:
        detect.layers = partial(predictions, layered=True)
    return detect


# Only suppress isolated scheduling quantities, never a longer entity,
# a calendar date, a private duration ("age: 8 days") or explicit policy spans.
_SCHEDULE = re.compile(
    r"(?:\b(?:due|reconcile|follow[- ]up|check[- ]in|respond|reply|review|deliver|return|retry|remind me)"
    r"[ \t]+(?:in|within|after)"
    r"|(?:^|(?<=[.!?;\n]))[ \t]*(?:please[ \t]+)?"
    r"(?:schedule|set|record|plan|allocate)[ \t]+(?:(?:a|the)[ \t]+)?"
    r"(?:shift|maintenance window|service window)[ \t]+(?:length|duration)[ \t]+of)"
    r"[ \t]+(?P<count>[0-9]{1,3})[ \t]+(?:minutes?|hours?|days?|weeks?)\b",
    re.I,
)


def _scheduled_counts(text, spans):
    if not spans:
        return ()
    quantities = {(m.start("count"), end) for m in _SCHEDULE.finditer(text)
                  for end in (m.end("count"), m.end())}
    return tuple(span for span in spans if span not in quantities)
