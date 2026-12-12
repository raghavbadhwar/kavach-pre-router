"""Changing compact CPU scheduling must preserve entity boundaries."""
import os

import pytest

from evaluation.compact_latency import CASES
from kavach_prerouter import local_ner


def test_compact_parallel_and_serial_predictions_match(monkeypatch):
    assets = os.environ.get("KAVACH_TEST_COMPACT_DIR")
    if not assets:
        pytest.skip("optional compact assets required")
    monkeypatch.setattr(local_ner, "_intra_threads", lambda: 1)
    serial = local_ner.load_ner(assets, local_ner.MODELS["compact"])
    monkeypatch.setattr(local_ner, "_intra_threads", lambda: 2)
    parallel = local_ner.load_ner(assets, local_ner.MODELS["compact"])
    long_text = "Café report. " + "Ship three parcels. " * 140 + "Contact avery@example.invalid."
    for source in (*CASES.values(), long_text, 'Patient MRN: QHG90871. "Blood type": "AB+"'):
        assert serial(source) == parallel(source)
