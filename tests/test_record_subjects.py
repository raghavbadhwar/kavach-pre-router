import json

import pytest

from kavach_prerouter.policy import Policy, ReviewRequired


@pytest.mark.parametrize("domain,task,record", [
    ("banking", "affordability", "For borrower Mira, monthly income: INR 82000. "
     "For borrower {name}, existing payment: INR 8700. Proposed payment: INR 4200."),
    ("banking", "affordability", "For borrower Mira, monthly income: INR 82000. "
     "उधारकर्ता {name} के लिए, existing payment: INR 8700. Proposed payment: INR 4200."),
    ("legal", "deadline", "Matter Mira's filing date: 2031-04-07. "
     "मामले {name} की ओर से, deadline date: 2031-05-07."),
    ("legal", "deadline", "For matter Mira, filing date: 2031-04-07. For case {name}, deadline date: 2031-05-07."),
    ("legal", "deadline", "Case #Mira-187. Filing date: 2031-04-07. Matter #{name}-187. Deadline date: 2031-05-07."),
    ("banking", "payment-summary", "Account no. Mira-04. Account no. {name}-04. Proposed payment: INR 4200."),
    ("legal", "deadline", "Case # Mira-04. Filing date: 2031-04-07. Matter # {name}-04. Deadline date: 2031-05-07."),
    ("legal", "deadline", "Case ID:Mira-04. Filing date: 2031-04-07. Matter ID:{name}-04. Deadline date: 2031-05-07."),
    ("banking", "payment-summary", "Account number: Mira-04. Account number: {name}-04. Proposed payment: INR 4200."),
    ("legal", "deadline", "मामला: Mira. दाखिला तिथि: 2031-04-07. मामला: {name}. अंतिम तिथि: 2031-05-07."),
])
def test_cross_subject_reference_prevents_cross_record_aggregation(domain, task, record):
    policy = Policy.from_env()
    assert json.loads(policy.project(record.format(name="Mira"), domain, task))
    with pytest.raises(ReviewRequired):
        policy.project(record.format(name="Ravi"), domain, task)


def test_two_roles_and_an_unrelated_private_annotation_can_describe_one_record():
    source = ("Borrower: Mira. Account #A-511. Proposed payment: INR 4200. "
              "Private note: for borrower Ravi, contact only by post.")
    assert json.loads(Policy.from_env().project(source, "banking", "payment-summary")) == {
        "currency": "INR", "proposed_payment": 4200,
    }


def test_two_borrowers_or_two_matters_stay_off_the_provider_wire(tmp_path):
    import httpx
    from evaluation.qualification.qualified_gateway import qualified_gateway
    from evaluation.synthetic_provider import fixture_provider

    cases = [
        ("banking", "affordability", "For borrower Mira, monthly income: INR 82000. "
         "उधारकर्ता {name} के लिए, existing payment: INR 8700. Proposed payment: INR 4200."),
        ("legal", "deadline", "Case #Mira-187. Filing date: 2031-04-07. "
         "मामला #{name}-187. Deadline date: 2031-05-07."),
    ]
    with fixture_provider() as local, fixture_provider() as external, qualified_gateway(
        tmp_path, local, external,
    ) as (url, issue, _), httpx.Client(base_url=url, trust_env=False) as client:
        for domain, task, template in cases:
            token = issue(domain, task, "source-owner", ["submit"])
            for name, expected_status in [("Ravi", 202), ("Mira", 200)]:
                before = len(local.requests)
                response = client.post("/v1/chat/completions", headers={"Authorization": "Bearer " + token}, json={
                    "model": "kavach-echo", "messages": [{"role": "user", "content": template.format(name=name)}],
                })
                assert response.status_code == expected_status
                assert len(local.requests) == before + int(expected_status == 200)
            assert b"Mira" not in local.requests[-1]["body"]
        assert not external.requests
