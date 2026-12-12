"""Synthetic multilingual punctuation, English documents and neutral controls."""
import json
from types import SimpleNamespace

import pytest

from kavach_prerouter.codex_privacy import check_reply, mask_prompt
from kavach_prerouter.egress_guard import check_egress
from kavach_prerouter.errors import GatewayError
from tests.test_context_privacy import FakeVault


@pytest.mark.parametrize("text, private, public", [
    ("PIN for loading bay: 9487. Return 23 crates.", "9487", "23 crates"),
    ("Backup code: B9AB-8FGH-6LMN. Ship today.", "B9AB-8FGH-6LMN", "Ship today"),
    ("API key demo_live_47fakeTEST please rotate", "demo_live_47fakeTEST", "please rotate"),
    ("VAT number: FR12345678901. 12 orders", "FR12345678901", "12 orders"),
    ("The beneficiary has health plan number NN-572-M. Report ready.", "NN-572-M", "Report ready"),
    ("Authorization: Basic ZmFrZTp0ZXN0\nRetries 2", "ZmFrZTp0ZXN0", "Retries 2"),
    ("The HTTP cookie sid=fiction; Path=/; Secure was rotated.", "sid=fiction; Path=/; Secure", "was rotated"),
    ('Cookie: user="demo session"; region=north\nQueue 5', 'user="demo session"; region=north', 'Queue 5'),
    ("Node [2001:db8::abcd]:8080 ready", "2001:db8::abcd", "ready"),
    ("Node ::ffff:192.0.2.8. Try again", "::ffff:192.0.2.8", "Try again"),
    ("Coordinates 41.1234 N, 123.4567 W. 32 boxes", "41.1234 N, 123.4567 W", "32 boxes"),
    ("Her blood type is AB negative. Queue 3.", "AB negative", "Queue 3"),
    ('{"employmentStatus":"on leave","units":13}', "on leave", "13"),
    ("Biometric identifier is BIO-1295822. Units 4", "BIO-1295822", "Units 4"),
])
def test_document_roundtrip(text, private, public):
    scope = SimpleNamespace(capabilities={"reveal"})
    vault = FakeVault()
    masked = mask_prompt(scope, "r", text, [], vault)
    assert private not in masked and public in masked
    check_egress(json.dumps({"content": masked}).encode())
    assert check_reply(scope, "r", masked, masked, vault)["answer"] == text
    assert private not in check_reply(scope, "r", masked, text, vault)["answer"]


@pytest.mark.parametrize("source", ["Cookie: session=synthetic", "PIN for lab: 7843", "Recovery code: A3-8B-7C"])
def test_independent_egress_guard(source):
    with pytest.raises(GatewayError, match="egress_privacy_hold"):
        check_egress(json.dumps({"content": source}).encode())


def test_cookie_size_holds_before_partial_release():
    with pytest.raises(GatewayError, match="unverified_protected_value"):
        mask_prompt(None, "r", "Cookie: session=" + "z" * 520, [], FakeVault())
