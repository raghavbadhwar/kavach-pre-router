import json

import httpx
import pytest

from evaluation.harness import gateway
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.person_context import discover, spans
from kavach_prerouter.security import Scope, issue_token


@pytest.mark.parametrize(("text", "expected"), [
    ("The rebate will be credited to Ivara Leth. Leave amount ₹4,720 visible.", "Ivara Leth"),
    ("Patient Nolia Strath confirmed the visit at noon.", "Nolia Strath"),
    ("इस जमा राशि की लाभार्थी देवाक्षी नुवेर हैं।", "देवाक्षी नुवेर"),
    ("भुगतान मेरुवी शैलुम के खाते में जमा किया जाएगा।", "मेरुवी शैलुम"),
    ("जिस व्यक्ति की जाँच की गई, वह वेमुकी त्रोवल हैं।", "वेमुकी त्रोवल"),
    ("उपस्थिति पर निर्वाशी सोरिल ने हस्ताक्षर किए।", "निर्वाशी सोरिल"),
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
