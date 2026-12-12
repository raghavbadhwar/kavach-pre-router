"""The procurement calculation is visible to a local assistant only."""
from dataclasses import replace

import pytest

from kavach_prerouter.codex_privacy import check_reply, mask_prompt
from kavach_prerouter.security import Scope
from tests.test_context_privacy import FakeVault

LOCAL = Scope("demo", "matter", "session", domain="privacy", task="assist", capabilities={"reveal"})
BID = "Base USD 410 million, rate 81.5%, bid USD 328 million."
TEXT = f"Procurement. {BID} Balance USD 8647. Account number: 65473198. PIN: 4893."


def test_local_comparison_preserves_only_operands():
    vault = FakeVault()
    masked = mask_prompt(LOCAL, "fixture", TEXT, [], vault)
    assert BID in masked
    assert all(s not in masked for s in ("8647", "65473198", "4893"))
    assert check_reply(LOCAL, "fixture", masked, masked, vault)["answer"] == TEXT
    invented = BID.replace("328", "781")
    assert "781" not in check_reply(LOCAL, "fixture", masked, invented, vault)["answer"]


@pytest.mark.parametrize("scope,text", [
    (replace(LOCAL, policy="CLOUD_ALLOWED"), TEXT),
    (replace(LOCAL, domain="banking", task="affordability"), TEXT),
    (LOCAL, BID),
    (LOCAL, TEXT.replace("rate", "interest")),
    (LOCAL, TEXT.replace("bid USD", "bid GBP")),
    (LOCAL, TEXT.replace("328 million", "328 billion")),
    (LOCAL, TEXT.replace("million.", "million salary.")),
])
def test_private_or_ambiguous_amounts_stay_masked(scope, text):
    masked = mask_prompt(scope, "fixture", text, [], FakeVault())
    assert "410" not in masked and "328" not in masked


def test_explicit_private_values_and_policy_still_win():
    start = TEXT.index("328")
    masked = mask_prompt(LOCAL, "fixture", TEXT, ["410"], FakeVault(), extra_spans=[(start, start + 3)])
    assert "410" not in masked and "328" not in masked


def test_reply_prefix_does_not_authorize_a_different_operand():
    sent = "Auction. Base $20, rate 75%, bid $189."
    reply = sent.replace("189.", "18.")
    checked = check_reply(LOCAL, "fixture", sent, reply, FakeVault())
    assert "$18" not in checked["answer"]
