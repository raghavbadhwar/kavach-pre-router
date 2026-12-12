import json
from pathlib import Path

import pytest

from kavach_prerouter import local_ner, role_detector
from kavach_prerouter.assist import _request_detector

MODEL = json.loads(Path(role_detector.__file__).with_name("roles.json").read_bytes())


@pytest.mark.parametrize("role", ["customer service representative", "Senior Network Engineer",
                                  "Regional Operations Analyst", "tax preparer", "pharmacist", "purchasing agent", "bus driver"])
def test_role_in_personal_context(role):
    text = f"👤 I work as a {role}. Call before 5."
    assert role in [text[a:b] for a, b in role_detector.spans(text, MODEL)]


@pytest.mark.parametrize("text", ["Hire a Senior Network Engineer.", "Upgrade the display driver.",
                                   "Run a background worker.", "Read the biometric identifier.",
                                   "A new tender is ready.", "Software\nEngineer", "Install a package manager."])
def test_omit_unrelated_fields(text):
    assert not list(role_detector.spans(text, MODEL))


def test_prediction_evidence_expires_at_request_boundary():
    calls = []

    def predict(text):
        calls.append(text)
        if text == "error":
            raise ValueError
        return [(0, len(text))]

    assert _request_detector(predict) is predict
    predict.source_context = True
    first = _request_detector(predict)
    assert first("A") == first("A") == ((0, 1),)
    assert first("AA") == ((0, 2),)
    with pytest.raises(ValueError):
        first("error")
    assert first("AA") == ((0, 2),)
    assert _request_detector(predict)("AA") == ((0, 2),)
    assert calls == ["A", "AA", "error", "AA"]


def test_missing_role_asset_fails_closed(monkeypatch):
    import os
    assets = os.getenv("KAVACH_TEST_COMPACT_DIR")
    if not assets:
        pytest.skip("compact profile required")
    read = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda p: b"{}" if p.name == "roles.json" else read(p))
    with pytest.raises(local_ner.GatewayError, match="local_ner_unavailable"):
        local_ner.load_ner(assets)
