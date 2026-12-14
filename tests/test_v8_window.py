from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import zlib

import pytest

from kavach_prerouter import assist_policy, local_ner
from kavach_prerouter.window_tagger import EMBEDDINGS, WindowTagger, features

ROOT = Path(local_ner.__file__).parent
ROLES = json.loads((ROOT / "roles.json").read_bytes())


@pytest.fixture
def model():
    pytest.importorskip("numpy")
    return WindowTagger((ROOT / "window.npz").read_bytes())


def test_smaller_bundle_reproduces_previous_context_table():
    for name, expected in local_ner.COMPACT_FILES.items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == expected
    table = zlib.decompress((ROOT / "context.bin").read_bytes())
    assert hashlib.sha256(table).hexdigest() == "cfcd9fca1ad95462ed0f7a8e6f302e832ae4d2ff665d58368d1239c4f0e04845"
    assert sum((ROOT / path).stat().st_size for path in local_ner.COMPACT_FILES) < 2**21


def test_review_binds_the_packaged_weights(tmp_path, monkeypatch):
    path = tmp_path / "policy"
    path.write_text(json.dumps(dict(schema_version=1, applications=["desk"], local_model="demo",
                                    ner_profile="compact")))
    path.chmod(0o600)
    monkeypatch.delenv("KAVACH_ASSIST_GLINER_DIR", raising=False)
    monkeypatch.setattr(assist_policy, "identify", lambda _: local_ner.MODELS["compact"])
    previous = assist_policy.AssistPolicy.load(path)
    for name in local_ner.COMPACT_FILES:
        monkeypatch.setitem(local_ner.COMPACT_FILES, name, "0" * 64)
        updated = assist_policy.AssistPolicy.load(path)
        assert updated.file_digest == previous.file_digest and updated.digest != previous.digest
        previous = updated


def test_feature_offsets_and_embedding_bounds():
    text = "✉️ Zoë O’Neil\n東京都, 123"
    rows = list(features(text, ROLES))
    assert [text[a:b] for (a, b), _ in rows][-5:] == ["Zoë", "O’Neil", "東京都", ",", "123"]
    assert all(0 <= ident < size for _, ids in rows
               for ident, (size, _) in zip(ids, EMBEDDINGS, strict=True))
    assert rows[0][1][-1] & 1 and rows[-1][1][-1] & 8 and rows[-3][1][-1] & 4


@pytest.mark.parametrize(("text", "expected"), [
    ("", []), ("\t  \n", []), ("!!!", []),
    ("🏥 Home language: French.", ["French"]),
    ("Our patient works as an electrical engineer in a small city and speaks Italian at home.",
     ["electrical engineer", "Italian"]),
    ("Translate this to Italian.", []), ("Install a video driver.", []), ("Reserve 123 seats.", []),
])
def test_context_and_negative_controls(model, text, expected):
    assert [text[a:b] for a, b in model.spans(text, ROLES)] == expected


def test_offsets_never_bridge_lines_or_punctuation(model, monkeypatch):
    monkeypatch.setattr(model, "_scores", lambda ids: [1.0] * len(ids))
    text = "📎 Zoë Li\nMaya\tNg, Ash"
    assert [text[a:b] for a, b in model.spans(text, ROLES)] == ["Zoë Li", "Maya\tNg", "Ash"]


@pytest.mark.parametrize("length", [1, 95, 96, 97, 193, local_ner.MAX_TOKENS])
def test_tiling_keeps_neighbour_context(model, length, monkeypatch):
    np = model.np
    ids = [row for _, row in features("payment 54 entries today " * ((length+3)//4), ROLES)][:length]
    actual = model._scores(ids)
    monkeypatch.setattr(model, "_project", lambda x, y: x @ y)
    np.testing.assert_allclose(actual, model._scores(ids), atol=2e-6)


def test_concurrent_requests_are_independent(model):
    def predict(text):
        return list(model.spans(text, ROLES))

    cases = ["Install a video driver.", "I work as a dental hygienist.", "Reserve 123 seats.", ""] * 10
    with ThreadPoolExecutor(max_workers=4) as workers:
        assert list(workers.map(predict, cases)) == list(map(predict, cases))


def test_bad_predictions_cannot_reach_a_decision(model):
    model.output[1][0] = float("nan")
    with pytest.raises(ValueError, match="Invalid local predictions"):
        list(model.spans("any text", ROLES))


def test_corrupt_window_model_holds(monkeypatch):
    assets = os.getenv("KAVACH_TEST_COMPACT_DIR")
    if not assets:
        pytest.skip("compact assets unavailable")
    monkeypatch.setitem(local_ner.COMPACT_FILES, "window.npz", "0" * 64)
    with pytest.raises(local_ner.GatewayError, match="local_ner_unavailable"):
        local_ner.load_ner(assets)


def test_hybrid_decision_survives_additional_evidence(monkeypatch):
    from kavach_prerouter import selective_ner

    calls = []
    text = "Pin 417 for Kestrel Lane"
    code, address = (4, 7), (12, len(text))

    def secondary(source):
        calls.append(("secondary", source))
        return (address,)

    def primary(_):
        pytest.fail("The compact model should run once through layers")

    def layers(source):
        calls.append(("primary", source))
        return (), (code,)

    primary.layers = layers
    monkeypatch.setattr(selective_ner, "load_ner", lambda *_: secondary)
    detect = selective_ner.supplement(primary, "local")
    assert detect(text) == (code, address)
    assert calls == [("primary", text), ("secondary", text)]


def test_layered_and_ordinary_predictions_share_the_final_offsets(monkeypatch):
    assets = os.getenv("KAVACH_TEST_COMPACT_DIR")
    if not assets:
        pytest.skip("requires compact detector")
    detector = local_ner.load_ner(assets, local_ner.MODELS["compact"])
    text = "collect the parcels at the depot"
    monkeypatch.setattr(WindowTagger, "spans", lambda *args: ())
    before = detector(text)
    assert detector.layers(text) == (before,)
    monkeypatch.setattr(WindowTagger, "spans", lambda *args: ((0, 7),))
    assert detector.layers(text) == (before, detector(text))
    assert any(start == 0 and end >= 7 for start, end in detector(text))
