"""Small English GLiNER adapter and offline inference checks."""
import os
from pathlib import Path

import pytest

from kavach_prerouter.errors import GatewayError
from kavach_prerouter.gliner_ner import _intra_threads, _windows, load
from kavach_prerouter.local_ner import MAX_CHARS, MAX_TOKENS, MODELS, load_ner


def test_every_possible_span_is_in_a_window():
    offsets = [sum(1 + j % 4 for j in range(i)) for i in range(151)]
    windows = list(_windows(offsets, 48))
    assert all(offsets[end] - offsets[start] <= 48 for start, end in windows)
    assert all(any(start <= i and i + 12 <= end for start, end in windows) for i in range(139))
    assert windows[-1][1] == 150


def test_windows_hold_instead_of_skipping_content():
    for offsets in ([0, 2, 600], list(range(1000))):
        with pytest.raises(ValueError):
            list(_windows(offsets, 12))


def test_unusable_assets_hold():
    with pytest.raises(GatewayError, match="local_ner_unavailable"):
        load(b"invalid", b"invalid")


@pytest.fixture(scope="module")
def detect():
    directory = os.environ.get("KAVACH_TEST_GLINER_DIR")
    if not directory:
        pytest.skip("optional GLiNER model is not staged")
    return load_ner(Path(directory), MODELS["gliner"])


def test_gliner_long_text_offsets_and_overlapping_windows(detect):
    text = "Café menu. " + "The public queue has 12 items. " * 70
    text += "My name is Alice Jones and my email is alice@example.invalid."
    spans = detect(text)
    assert all(0 <= a < b <= len(text) for a, b in spans)
    assert all(left[1] < right[0] for left, right in zip(spans, spans[1:]))
    for private in ("Alice Jones", "alice@example.invalid"):
        assert any(private in text[a:b] for a, b in spans)


def test_gliner_never_silently_truncates(detect):
    assert detect(" \n\t") == ()
    for text in ("x" * (MAX_CHARS + 1), "a " * (MAX_TOKENS + 1), "unusual" * 700):
        with pytest.raises(GatewayError, match="local_ner_unavailable"):
            detect(text)


def test_intra_threads_respect_affinity(monkeypatch):
    monkeypatch.setattr(os, "sched_getaffinity", lambda _: {7}, raising=False)
    assert _intra_threads() == 1
    monkeypatch.setattr(os, "sched_getaffinity", lambda _: set(range(8)))
    assert _intra_threads() == 2
    monkeypatch.delattr(os, "sched_getaffinity")
    assert _intra_threads() == 1


def test_gliner_parallel_preserves_spans(detect, monkeypatch):
    monkeypatch.setattr(os, "sched_getaffinity", lambda _: {0}, raising=False)
    serial = load_ner(Path(os.environ["KAVACH_TEST_GLINER_DIR"]), MODELS["gliner"])
    for text in ("Follow-up in 14 days.", "Contact María O’Dell at fixture@example.invalid.",
                 "Please send the report to [MASK] in Toronto.", "Customer ID 000702. DOB 1980-03-14."):
        assert detect(text) == serial(text)
