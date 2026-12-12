"""Synthetic credential and public instruction controls."""

from types import SimpleNamespace

import pytest

from kavach_prerouter.codex_privacy import mask_prompt, check_reply
from kavach_prerouter.credential_spans import spans
from tests.test_context_privacy import FakeVault


@pytest.mark.parametrize("text,secret", [
    ("My verification code is 54 02 18.", "54 02 18"),
    ("Use 0045-68 as your one-time password.", "0045-68"),
    ("Enter 900183 to log in to the app.", "900183"),
    ("Please use PIN – 0438.", "0438"),
    ('{"user_id":"fixture.user_82"}', "fixture.user_82"),
    ("Account no. 183-940-128 is pending.", "183-940-128"),
    ("Card ending in 0021.", "0021"),
    ("Routing number 123456780", "123456780"),
    ("Sort code 10-20-30", "10-20-30"),
    ("SWIFT code: TSTBZZ11", "TSTBZZ11"),
    ("IBAN GB00 TEST 1234 5678 9012 34.", "GB00 TEST 1234 5678 9012 34"),
    ("Transfer to account ACCT-567891.", "ACCT-567891"),
    ("Password for the demo portal is fakeF0am!.", "fakeF0am!"),
    ("Set the access key to 'synthetic only'.", "synthetic only"),
    ("User north_river signed in.", "north_river"),
    ('Use password "fog stone" please.', "fog stone"),
    ("Account ID AC-739014.", "AC-739014"),
    ("Contact @river.desk for support.", "@river.desk"),
    ("The login name is lakewood.", "lakewood"),
])
def test_credential_coverage_and_local_restoration(text, secret):
    assert secret in {text[a:b] for a, b in spans(text)}
    vault = FakeVault()
    scope = SimpleNamespace(capabilities={"reveal"})
    source = f"{text} Again {secret}."
    sent = mask_prompt(scope, "test", source, [], vault)
    assert secret not in sent
    assert check_reply(scope, "test", sent, sent, vault)["answer"] == source
    assert secret not in check_reply(scope, "test", sent, text, vault)["answer"]


@pytest.mark.parametrize("text", [
    "Please document the password requirements.",
    "The user guide contains 2026 examples.",
    "Show ACCOUNT SETTINGS for the test group.",
    "The routing diagram is public.",
    "Sort 500 items by year.",
    "Review the OTP expiration settings.",
    "Verify the account balance for this quarter.",
    "The card reader status is public.",
    "Use 2400 to calculate the subtotal.",
])
def test_credential_context_preserves_public_instructions(text):
    assert not list(spans(text))
