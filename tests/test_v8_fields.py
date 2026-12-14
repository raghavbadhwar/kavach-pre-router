"""Operator-owned field names in fictional records, without a value dictionary."""

import json

import pytest

from evaluation.field_workflows import run
from kavach_prerouter.assist_context import Context
from kavach_prerouter.assist_policy import AssistPolicy
from kavach_prerouter.errors import GatewayError
from kavach_prerouter.field_spans import private_values
from kavach_prerouter.security import Scope
from tests.test_assist_cloud import MODEL, SUBMIT, answer, connected, prepare


def policy(tmp_path, fields, **kwargs):
    path = tmp_path / "policy"
    path.write_text(json.dumps(dict(schema_version=1, local_model="fixture", applications=["desk"],
                                    private_fields=fields, **kwargs)))
    path.chmod(0o600)
    return AssistPolicy.load(path)


@pytest.mark.parametrize("fields", [
    "Trial lot", None, [True], ["trial_lot", "TrialLot"], ["missing:"], ["*"],
    [" ".join(["word"] * 5)], ["x" * 38], [f"a{i}" for i in range(129)],
])
def test_invalid_or_duplicate_labels(tmp_path, fields):
    with pytest.raises(GatewayError, match="invalid_assist_policy"):
        policy(tmp_path, fields)


@pytest.mark.parametrize("text,values", [
    ("Trial lot: wide pine and maple\nCount: 76", {"wide pine and maple"}),
    ("**TRIAL-LOT**: 'elm lane'\n", {"elm lane"}),
    (r'{"trial\u004cot":"caf\u00e9","size":27}', {r"caf\u00e9", "café"}),
    ('{"trialLot":\n  "maple","size":27}', {"maple"}),
    ('{"trialLot":12345,"size":27}', {"12345"}),
    ('trial_lot,Order count\r\n"firm ""A"", UK",4\r\n"two\nlines",7', {'firm ""A"", UK', 'firm "A", UK', "two\nlines"}),
    ('count\tTRIAL_LOT\tchapter\n3\tspring\ttwo\n5\tautumn\tthree', {"spring", "autumn"}),
    ("| Field | Value |\n| --- | --- |\n| Trial lot | citrus ridge |", {"citrus ridge"}),
    ("Public trial lot: public\nTrialLots: also public", set()),
])
def test_supported_scalar_representations(tmp_path, text, values):
    assert private_values(text, policy(tmp_path, ["Trial lot"]).private_fields) == values


@pytest.mark.parametrize("bad", [
    r'{"trialLot":"maple","public":"m\u0061ple"}',
    'Trial lot: "maple', 'Trial lot: ' + 'x'*513, '{"trialLot": ["x", "y"]}',
    '{"trialLot":{"value":"maple"}}', r'{"trialLot":"\ud800"}', 'trial_lot,count\n"maple,3',
    'trial_lot,count\n"maple" tail,3', 'trial_lot,count\nmaple,3,4', 'trial_lot,count\nmaple',
    'trial_lot,count\n' + '\n'.join(f'item{i},3' for i in range(129)),
])
def test_malformed_or_over_limit_holds_before_dispatch(tmp_path, monkeypatch, bad):
    with connected(tmp_path, monkeypatch, reviewed=True, private_fields=["trial lot"]) as (api, auth, calls, _, _):
        held = api.post(SUBMIT, headers=auth(), data={"model": MODEL, "purpose": "assistants", "prompt": "Check."},
                        files={"file": ("sample.txt", bad, "text/plain")})
        assert held.status_code == 422
        assert "maple" not in held.text and not calls


def test_no_memory_write_or_inference_across_tasks(tmp_path):
    class Vault:
        def assistant_terms(self, scope, namespace, terms=()):
            assert not terms
            return ()

    operator = policy(tmp_path, ["Trial lot"], context_memory=True)
    vault = Vault()
    scope = Scope("tenant", "matter", "session")
    first = Context(operator, vault, scope, ["check maple", "trial_lot: maple"], None)
    assert first.spans("check maple", False) == [(6, 11)]
    first.commit(scope, vault)
    assert not Context(operator, vault, scope, ["check maple"], None).spans("check maple", False)
    assert not operator.private_terms


def test_generated_values_are_never_restored_as_references(tmp_path, monkeypatch):
    with connected(tmp_path, monkeypatch, reviewed=True, private_fields=["trial lot"]) as fixture:
        api, auth, calls, replies, _ = fixture
        owner = auth(reveal=True)
        reviewer = auth(reviewer=True, actor="reviewer")
        held = api.post(SUBMIT, headers=owner, data={"model": MODEL, "purpose": "assistants", "prompt": "Check MAPLE."},
                        files={"file": ("sample.txt", "trial_lot: maple", "text/plain")})
        path, approval, wire = prepare(api, reviewer, held)
        assert b"maple" not in wire.lower() and not calls
        assert api.post(path + "/approve", headers=reviewer, json=approval).status_code == 200
        replies.append(answer("maple.\nTrial lot: fir wood\nCopied FIR WOOD."))
        result = api.post(path + "/assist-dispatch", headers=owner, json=approval)
        assert result.status_code == 200
        assert "maple" not in result.text.lower() and "fir wood" not in result.text.lower()
        assert result.text.count("[REDACTED]") == 3


def test_six_industries_without_a_model_or_value_list(tmp_path):
    report = run(tmp_path, True)
    assert report["totals"] == dict(attempts=96, field_hidden=96, repeat_hidden=96, public_fact_present=96, exact_reply=96)
