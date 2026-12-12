import json
from unittest.mock import Mock

import pytest

from kavach_prerouter import assist_policy, selective_ner
from kavach_prerouter.errors import GatewayError
from kavach_prerouter.local_ner import MODELS


def test_selective_pass_preserves_offsets_and_fails_closed(monkeypatch):
    extra = Mock(return_value=((10, 13), (0, 3)))
    monkeypatch.setattr(selective_ner, "load_ner", lambda *_: extra)
    detect = selective_ner.supplement(lambda _: ((0, 3),), "local")
    assert detect.source_context
    assert detect("Sun rose in 2020") == ((0, 3),)
    assert detect("123 is my pin") == ((0, 3),)
    extra.assert_not_called()
    text = "Sam's PIN 347"
    assert detect(text) == ((0, 3), (10, 13))
    extra.assert_called_once_with(text)
    extra.side_effect = GatewayError(422, "local_ner_unavailable")
    with pytest.raises(GatewayError):
        detect("Use AbCdEfGhIjKl")


def test_secondary_bound_to_review_policy(monkeypatch, tmp_path):
    path = tmp_path / "policy"
    path.write_text(json.dumps(dict(schema_version=1, local_model="demo", applications=["desk"])))
    path.chmod(0o600)
    monkeypatch.delenv("KAVACH_ASSIST_GLINER_DIR", raising=False)
    monkeypatch.setenv("KAVACH_ASSIST_NER_DIR", "compact")
    monkeypatch.setattr(assist_policy, "identify", MODELS.__getitem__)
    baseline = assist_policy.AssistPolicy.load(path)
    monkeypatch.setenv("KAVACH_ASSIST_GLINER_DIR", "local")
    assert assist_policy.AssistPolicy.load(path).digest != baseline.digest
    monkeypatch.setenv("KAVACH_ASSIST_NER_DIR", "standard")
    with pytest.raises(GatewayError):
        assist_policy.AssistPolicy.load(path)


def test_irregular_acronym_triggers_extra_review():
    assert selective_ner._suspect("Access via ABCDxYexample", ())


def test_long_cookie_includes_assignment():
    from kavach_prerouter.credential_spans import spans
    text = "opaque_key=" + "aB7." * 35
    assert (0, len(text)) in spans(text)
