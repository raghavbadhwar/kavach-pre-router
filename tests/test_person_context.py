import json

import httpx
import pytest

from evaluation.harness import gateway
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.person_context import discover, public_spans, spans
from kavach_prerouter.security import Scope, issue_token


@pytest.mark.parametrize(("text", "expected"), [
    ("The rebate will be credited to Ivara Leth. Leave amount ₹4,720 visible.", "Ivara Leth"),
    ("Patient Nolia Strath confirmed the visit at noon.", "Nolia Strath"),
    ("इस जमा राशि की लाभार्थी देवाक्षी नुवेर हैं।", "देवाक्षी नुवेर"),
    ("भुगतान मेरुवी शैलुम के खाते में जमा किया जाएगा।", "मेरुवी शैलुम"),
    ("जिस व्यक्ति की जाँच की गई, वह वेमुकी त्रोवल हैं।", "वेमुकी त्रोवल"),
    ("उपस्थिति पर निर्वाशी सोरिल ने हस्ताक्षर किए।", "निर्वाशी सोरिल"),
    ("Ivara Leth asked about the benefit payment. The fax service is available.", "Ivara Leth"),
    ("नेवाक्षी शेरविल checked in at the clinic for her scheduled visit.", "नेवाक्षी शेरविल"),
    ("सिरुजा देवारिल ने कल की जाँच रिपोर्ट माँगी।", "सिरुजा देवारिल"),
])
def test_contextual_evidence_selects_person_spans(text, expected):
    assert {text[start:end] for start, end in spans(text, discover(text))} == {expected}


@pytest.mark.parametrize("text", [
    "The payment was remitted to North Wind Bank. Reference OPS-HYRA.",
    "Applicant Services Team confirmed a queue delay.",
    "भुगतान स्थानीय सेवा केंद्र के खाते में जमा किया गया।",
    "The alias used by the patient portal is Main Queue.",
])
def test_context_excludes_institutions_and_operational_labels(text):
    assert not spans(text, discover(text))


@pytest.mark.parametrize(("text", "expected"), [
    ("Veldra Merrin goes by Ravennu on the roster. Ravennu called again.", {"Veldra Merrin", "Ravennu"}),
    ("नुराली सेनविक ने फ़ाइल में उपनाम Melodra दर्ज किया है।", {"नुराली सेनविक", "Melodra"}),
])
def test_context_selects_both_people_and_aliases(text, expected):
    assert {text[start:end] for start, end in spans(text, discover(text))} == expected


@pytest.mark.parametrize(("text", "expected"), [
    ("The help counter will be closed Monday.", {"Monday"}),
    ('{"public_routing":"MORA-427","public_notice":"ATM शाम को खुलेगा"}', {"MORA", "ATM"}),
    ("Employee name: Monday. The visitor code was MORA-427.", set()),
])
def test_person_exceptions_require_operational_context(text, expected):
    assert {text[start:end] for start, end in public_spans(text)} == expected


def test_contextual_name_and_alias_bind_across_messages_and_restore_exactly(tmp_path):
    messages = [
        "The claimant uses the alias Ivara Leth during calls.",
        "Call back Ivara if the slot changes. Retain the inventory label Ivaran Plate.",
        "Ivara Leth’s claim was approved for 5 units.",
    ]
    with fixture_provider() as local, gateway(tmp_path, local) as (url, key, _), httpx.Client(
        base_url=url, trust_env=False,
    ) as api:
        auth = {"Authorization": "Bearer " + issue_token(key, Scope("tenant", "claim", "session"))}
        response = api.post("/v1/chat/completions", headers=auth, json={"model": "kavach-echo", "messages": [
            {"role": "user", "content": text} for text in messages
        ]})
        assert response.is_success
        assert response.json()["choices"][0]["message"]["content"] == messages[-1]
        sent = json.loads(local.requests[0]["body"])["messages"]
        assert "Ivara Leth" not in sent[0]["content"] + sent[2]["content"]
        assert "Call back Ivara " not in sent[1]["content"]
        assert "Ivaran Plate" in sent[1]["content"]
        assert "5 units" in sent[2]["content"]


@pytest.mark.parametrize("action", [
    "Follow-up in 12 days.",
    "Check-in within 3 hours.",
    "Call-back scheduled after 20 minutes.",
    "Drop-off due in 1 week.",
])
def test_timed_compound_actions_preserve_operational_instructions(action):
    from kavach_prerouter.protection import analyze_text

    text = f'Client name: "Kai Hale". {action}'
    assert {text[a:b] for a, b in public_spans(text)} == {action.partition("-")[0]}
    assert analyze_text(text, structural=True).render(lambda *_: "[hidden]") == f'Client name: "[hidden]". {action}'


def test_scheduling_exception_does_not_relax_explicit_masking_or_other_names():
    from kavach_prerouter.protection import analyze_text

    for text in ("Patient name: Follow-Up", "Contact Follow-up in 3 days.",
                 "Mary-Jane in 2 days.", "Follow-up discussed elsewhere."):
        assert not public_spans(text)
    text = "Follow-up after 4 days."
    assert analyze_text(text, structural=True, extra_spans=[(0, 6)]).ranges == ((0, 6),)
