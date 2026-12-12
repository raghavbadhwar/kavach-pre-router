"""Compact dynamic windows retain independent token IDs and exact input shapes."""
import os

import pytest

from kavach_prerouter import local_ner


def test_compact_onnx_request_local_masks(monkeypatch):
    assets = os.getenv("KAVACH_TEST_COMPACT_DIR")
    if not assets:
        pytest.skip("optional compact model required")
    import numpy as np
    import onnxruntime as ort

    calls = []

    def run(session, outputs, feeds):
        ids = feeds["input_ids"]
        mask = feeds["attention_mask"]
        types = feeds["token_type_ids"]
        calls.append((ids, mask, types))
        return [np.zeros((*ids.shape, local_ner.MODELS["compact"].classes), dtype=np.float32)]

    monkeypatch.setattr(ort.InferenceSession, "run", run)
    detect = local_ner.load_ner(assets, local_ner.MODELS["compact"])
    detect("the " * 1000)
    detect("the")
    assert [ids.shape[1] for ids, _, _ in calls] == [512, 512, 110, 3]
    for ids, mask, types in calls:
        assert ids.shape == mask.shape == types.shape
        assert ids.dtype == mask.dtype == types.dtype == np.int64
        assert mask.all() and not types.any()
        assert (ids[0, 0], ids[0, -1]) == (101, 102)
    for index in (1, 2):
        assert np.shares_memory(calls[0][index], calls[2][index])
        assert not np.shares_memory(calls[0][index], calls[3][index])
