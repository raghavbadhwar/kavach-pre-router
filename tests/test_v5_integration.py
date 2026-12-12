"""V5 release, policy binding and restoration with synthetic inputs."""
import os
from types import SimpleNamespace

import pytest

from kavach_prerouter.codex_privacy import mask_prompt, check_reply
from kavach_prerouter.errors import GatewayError
from tests.test_assist_cloud import connected, MODEL, SUBMIT, prepare
from tests.test_context_privacy import FakeVault


@pytest.mark.parametrize("text,values", [
    ("Account number: 81026842. Compare 8102-6842.", ("81026842", "8102-6842")),
    ("Agent Mozilla/5.0 (X11; Linux x86_64) Gecko/20100101 Firefox/135.0 today.",
     ("Mozilla", "Firefox", "Gecko", "Linux")),
    ("Visit https://test.example.invalid/t/4382?code=demo now.", ("4382", "test.example.invalid")),
    ("Server at 192.0.2.6.", ("192.0.2.6",)),
    ("Contact (202) 555-0124 or use PIN - 0451.", ("555-0124", "0451")),
    ("BTC address 1BoatSLRHtKNngkdXEeobR76b53LETtpyT.", ("1BoatSLRHtKNngkdXEeobR76b53LETtpyT",)),
])
def test_complete_source_and_restoration(text, values):
    vault = FakeVault()
    scope = SimpleNamespace(capabilities={"reveal"})
    masked = mask_prompt(scope, "demo", text, [], vault)
    assert all(v not in masked for v in values)
    assert check_reply(scope, "demo", masked, masked, vault)["answer"] == text


@pytest.mark.parametrize("profile", ["compact", "gliner"])
def test_profile_pinning_and_review(tmp_path, monkeypatch, profile):
    path = os.getenv(f"KAVACH_TEST_{profile.upper()}_DIR")
    if not path:
        pytest.skip("optional detector assets required")
    monkeypatch.setenv("KAVACH_ASSIST_NER_DIR", path)
    with pytest.raises(GatewayError, match="assist_ner_profile_mismatch"):
        with connected(tmp_path, monkeypatch, ner_profile="standard"):
            pytest.fail("profile silently changed")
    other = tmp_path / "reviews"
    other.mkdir()
    with connected(other, monkeypatch, reviewed=True, ner_profile=profile) as (api, auth, calls, _, _):
        prompt = "Alice Turner lives in London. Contact her at fixture@example.invalid."
        submitter, reviewer = auth(reveal=True), auth(reviewer=True, actor="reviewer")
        held = api.post(SUBMIT, headers=submitter, json={"model": MODEL, "prompt": prompt})
        path, approval, wire = prepare(api, reviewer, held)
        assert all(value not in wire for value in (b"Alice", b"Turner", b"fixture@example.invalid"))
        api.post(path + "/approve", headers=reviewer, json=approval).raise_for_status()
        answer = api.post(path + "/assist-dispatch", headers=submitter, json=approval)
        assert answer.status_code == 200 and calls[0].content == wire
        text = answer.json()["choices"][0]["message"]["content"]
        # Upon restoration only issued identifiers are guaranteed. The aggressive
        # detector may additionally redact ordinary words in the generated text.
        assert text.startswith("Reply to Alice Turner") and text.endswith("fixture@example.invalid.")
        assert "<KAVACH_" not in text


def test_reply_ner_offsets_preserve_known_tokens_and_hide_new_values():
    def detector(visible):
        assert "[MASK]" in visible and "KAVACH_" not in visible
        start = visible.index("New Secret")
        return [(start, start + len("New Secret"))]

    detector.placeholder = "[MASK]"
    vault = FakeVault()
    scope = SimpleNamespace(capabilities={"reveal"})
    email = "case@example.invalid"
    sent = mask_prompt(scope, "demo", email, [], vault)
    result = check_reply(scope, "demo", sent, sent + " and New Secret", vault, ner=detector)
    assert result["answer"] == email + " and [REDACTED]"
