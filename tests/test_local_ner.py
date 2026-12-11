"""Offline NER adapter; set KAVACH_TEST_NER_DIR for actual inference."""
import os

import pytest

from kavach_prerouter.errors import GatewayError
from kavach_prerouter.local_ner import MAX_CHARS, _complete_spans, load_ner


def test_partial_wordpieces_cover_whole_handles_and_compound_names():
    text = "Report: Kai.Alpha_47 and O’Malley-Jones."
    found = [(text.index(s), text.index(s) + len(s)) for s in ("Kai", "Alpha", "Malley")]
    assert [text[a:b] for a, b in _complete_spans(text, found)] == ["Kai.Alpha_47", "O’Malley-Jones"]


def test_missing_and_corrupt_assets_fail_closed(tmp_path):
    with pytest.raises(GatewayError, match="local_ner_unavailable"):
        load_ner(tmp_path)
    (tmp_path / "model_quantized.onnx").write_bytes(b"bad")
    (tmp_path / "tokenizer.json").write_text("{}")
    with pytest.raises(GatewayError, match="local_ner_unavailable"):
        load_ner(tmp_path)


@pytest.fixture(scope="module")
def ner():
    directory = os.environ.get("KAVACH_TEST_NER_DIR")
    if not directory:
        pytest.skip("optional pinned model is not staged")
    return load_ner(directory)


def test_real_english_entities_and_neutral_control(ner):
    text = "Alice Turner met Martin Hale in London."
    values = {text[a:b] for a, b in ner(text)}
    assert {"Alice Turner", "Martin Hale", "London"} <= values
    assert ner("The public queue has 12 items.") == ()


def test_long_input_is_windowed_and_offsets_are_python_characters(ner):
    text = "Café report. " + ("The public queue has 12 items. " * 90) + " Alice Turner met Martin Hale in London."
    spans = ner(text)
    assert {"Alice Turner", "Martin Hale"} <= {text[a:b] for a, b in spans}
    with pytest.raises(GatewayError, match="local_ner_unavailable"):
        ner("x" * (MAX_CHARS + 1))
