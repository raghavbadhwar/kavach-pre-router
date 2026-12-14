"""Input inference reuse is optional, bounded and separate from authorization."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
from threading import Barrier

import pytest

from kavach_prerouter import assist_context, assist_policy, local_ner
from kavach_prerouter.assist_context import DetectionCache
from kavach_prerouter.assist_policy import AssistPolicy
from kavach_prerouter.errors import GatewayError
from kavach_prerouter.security import Scope
from tests.test_assist_cloud import CHAT, MODEL, connected, user

SCOPE = Scope("tenant", "matter", "session", actor="actor", application="app", jti="one")


def test_offsets_only_no_renewal_and_no_sharing_across_credentials(monkeypatch):
    now = 5
    monkeypatch.setattr(assist_context, "monotonic", lambda: now)
    calls = 0

    def detect(text):
        nonlocal calls
        calls += 1
        return [(0, len(text))]

    cache = DetectionCache(3)
    assert cache.bind(SCOPE, detect) is detect
    detect.source_context = True
    assert cache.bind(replace(SCOPE, jti=None), detect) is detect
    phrase = "Synthetic text for the workshop"
    first = cache.bind(SCOPE, detect)
    assert first(phrase) == ((0, len(phrase)),)
    now = 7
    assert cache.bind(SCOPE, detect)(phrase) == first(phrase)
    assert calls == 1
    assert all(isinstance(k, bytes) and len(k) == 32 and v == (8, ((0, len(phrase)),))
               for k, v in cache._entries.items())
    now = 8
    first(phrase)
    first(phrase + ".")
    assert calls == 3
    for name in ("tenant", "matter", "session", "actor", "application", "jti", "realm", "policy", "domain", "task"):
        cache.bind(replace(SCOPE, **{name: "other"}), detect)(phrase)
    assert calls == 13
    DetectionCache(3).bind(SCOPE, detect)(phrase)
    assert calls == 14


def test_failed_or_large_predictions_are_not_retained():
    def predict(text):
        if not text:
            raise GatewayError(422, "local_ner_unavailable")
        return [(i, i+1) for i in range(len(text))]

    predict.source_context = True
    cache = DetectionCache(10)
    run = cache.bind(SCOPE, predict)
    with pytest.raises(GatewayError):
        run("")
    assert len(run("a"*129)) == 129 and not cache._entries
    for i in range(310):
        run(str(i))
    assert len(cache._entries) == 256


def test_inference_never_blocks_a_different_worker():
    barrier = Barrier(2, timeout=5)

    def predict(text):
        barrier.wait()
        return [(0, 1)]

    predict.source_context = True
    cache = DetectionCache(3)
    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(cache.bind(SCOPE, predict), ["same", "same"])) == [((0, 1),)]*2
    assert len(cache._entries) == 1


@pytest.mark.parametrize("setting", [True, False, -1, 61, 1.0, "30", None, 30])
def test_invalid_cache_age_or_missing_detector_stops_setup(tmp_path, monkeypatch, setting):
    monkeypatch.delenv("KAVACH_ASSIST_NER_DIR", raising=False)
    path = tmp_path / "policy"
    path.write_text(json.dumps(dict(schema_version=1, applications=["desk"], local_model="local",
                                    detection_cache_seconds=setting)))
    path.chmod(0o600)
    with pytest.raises(GatewayError, match="invalid_assist_policy"):
        AssistPolicy.load(path)


def test_repeated_inputs_still_check_each_reply_and_live_policy(tmp_path, monkeypatch):
    calls = []
    text = "Contact: avery.fixture@example.invalid"

    def predict(source):
        calls.append(source)
        return ()

    predict.source_context = True
    monkeypatch.setenv("KAVACH_ASSIST_NER_DIR", "fixture")
    monkeypatch.setattr(assist_policy, "identify", lambda _: local_ner.MODELS["compact"])
    monkeypatch.setattr(local_ner, "load_ner", lambda *args: predict)
    with connected(tmp_path, monkeypatch, detection_cache_seconds=30) as (api, auth, wires, _, policy):
        request = {"model": MODEL, "messages": [user(text)]}
        owner = auth(reveal=True)
        for _ in range(2):
            result = api.post(CHAT, headers=owner, json=request)
            assert result.status_code == 200
            assert result.json()["choices"][0]["message"]["content"] == "Reply to " + text
        assert calls.count(text) == 1
        assert sum(source.startswith("Reply to ") for source in calls) == 2
        assert len(wires) == 2 and all(b"example.invalid" not in item.content for item in wires)
        policy.write_text(policy.read_text()+"\n")
        assert api.post(CHAT, headers=owner, json=request).status_code == 409
        assert len(wires) == 2
