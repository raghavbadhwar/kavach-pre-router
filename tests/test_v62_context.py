import os
from pathlib import Path

import pytest

from kavach_prerouter import context_detector, local_ner


def test_offsets_and_line_boundaries():
    class Positive:
        def __getitem__(self, index):
            assert 0 <= index < context_detector.SIZE
            return 100

    text = "🌐 Zoë Ng\nRenée, Li"
    assert [text[a:b] for a, b in context_detector.spans(text, Positive())] == [
        "Zoë Ng", "Renée", "Li"
    ]


def test_corrupt_supplement_holds(monkeypatch):
    assets = os.getenv("KAVACH_TEST_COMPACT_DIR")
    if not assets:
        pytest.skip("compact assets unavailable")
    original = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda p: b"bad" if p.name == "context.bin" else original(p))
    with pytest.raises(local_ner.GatewayError, match="local_ner_unavailable"):
        local_ner.load_ner(assets)
