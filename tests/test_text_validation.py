"""Ensure the ASCII validation fast path preserves the original contract."""

import random

import pytest

from kavach_prerouter.document_worker import validate_text


def reference(text, pdf=False):
    allowed = "\t\r\n\f" if pdf else "\t\r\n"
    if not text.strip() or any(c not in allowed and (ord(c) < 32 or 127 <= ord(c) <= 159) for c in text):
        raise ValueError("Expected non-empty text")
    return text


def outcome(fn, text, pdf):
    try:
        return ("ok", fn(text, pdf=pdf))
    except ValueError as error:
        return ("error", str(error))


@pytest.mark.parametrize("pdf", [False, True])
def test_control_and_unicode_equivalence(pdf):
    cases = ["", " \t\r\n", "plain English", "नमस्ते", "é\u200b", "\ud800"]
    # Include every ASCII byte in isolation and embedded, plus the C1 range.
    cases += [prefix + chr(i) + suffix for i in range(160)
              for prefix, suffix in (("", ""), ("before", "after"))]
    rng = random.Random(1729)
    cases += ["".join(chr(rng.randrange(128)) for _ in range(rng.randrange(128))) for _ in range(500)]
    for text in cases:
        assert outcome(validate_text, text, pdf) == outcome(reference, text, pdf)
