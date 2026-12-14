"""Keep record values, computations and outputs on the operator's machine."""
from io import BytesIO, TextIOWrapper
import json
import subprocess
import sys
from unittest.mock import patch

import pytest

from kavach_prerouter import drafts
from tests.test_assist_sdk import assist, captured, credential
from tests.test_setup_kavach import setup

RECORD = {"recipient": "Alex Example", "facts": {"Office": "North wing"},
          "change": {"before": "80000", "after": "100000", "currency": "INR"}}
OPENING = "Here is the latest update."
CLOSING = "Thank you for your time."
WORDING = f"{OPENING}\n[details]\n{CLOSING}"


def command(*args, data=RECORD):
    return subprocess.run([sys.executable, "-m", "kavach_prerouter.drafts", *args],
                          text=True, input=json.dumps(data), capture_output=True, timeout=12)


def test_generate_once_locally_render_many_with_no_private_fields_on_wire(tmp_path):
    with assist(tmp_path) as (url, key, ledger, provider):
        token = tmp_path / "agent.token"
        token.write_text(credential(key, ledger))
        token.chmod(0o600)
        flags = ("--token-file", str(token), "--gateway", url)
        rows = [dict(RECORD, recipient=f"Recipient {i}", facts={"Office": f"Wing {i}"}) for i in range(100)]
        with patch("evaluation.synthetic_provider.text_values", return_value=[f"{OPENING}\n{CLOSING}"]):
            result = command("update", "--use-assistant", *flags, data=rows)
            assert result.returncode == 0 and not result.stderr
            rendered = json.loads(result.stdout)
            assert len(rendered) == 100 and len(provider.requests) == 1
            for i, body in enumerate(rendered):
                assert body == (f"Dear Recipient {i},\n\n{OPENING}\n\nOffice: Wing {i}\n"
                                f"Previous amount: INR 80,000.00\nNew amount: INR 100,000.00\n"
                                f"Change: INR +20,000.00 (+25.00%)\n\n{CLOSING}")
            first = captured(provider)
            assert first["messages"][1:] == [{"role": "user", "content": drafts.public_instruction("update")}]
            reused = command("update", "--generate", *flags, data={"invalid": "Ignored"})
            assert reused.stdout.strip() == WORDING and captured(provider) == first
            template = tmp_path / "wording.txt"
            template.write_text(reused.stdout)
            assert command("update", "--template", str(template), data=rows).stdout == result.stdout
            assert len(provider.requests) == 2


@pytest.mark.parametrize("line", [
    "No approved layout.", "Email me at demo@example.invalid.\nThank you.",
    "Please pay 99.\nThank you.", "Check the link.\n[other]\nSee above.",
    "Hi.\n[details]\n[details]\nBye.", "Welcome.\n[details]\nSee https://example.invalid.",
    "Welcome.\n[details]\n<KAVACH_abcdef>", "Welcome!\n[details]\n[REDACTED]",
])
def test_bad_wording_cannot_receive_data(line):
    with pytest.raises(ValueError):
        drafts._wording(line, generated=True)


@pytest.mark.parametrize("raw", [
    b"[]", b'{"recipient":"A","recipient":"B","facts":{"key":"x"}}',
    b'{"recipient":"A","facts":{"field":"one\\ntwo"}}',
    b'{"recipient":"A","extra":"extra"}', b'{"recipient":"A","facts":{"Change":"value"}}',
    b'{"recipient":"A","change":{"before":"0","after":"51","currency":"USD"}}',
    b'{"recipient":"A","change":{"before":10.0,"after":"12","currency":"USD"}}',
    b'{"recipient":"A","change":{"before":"10","after":"1e6","currency":"USD"}}',
    b'{"recipient":"A","facts":{"x":"[details]"}}', b'{"recipient":"A","facts":{}}',
    b'{"recipient":"A","facts":{"note":"\\u001b"}}', b"\xff",
])
def test_invalid_batch_causes_no_output_or_model_request(raw, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", TextIOWrapper(BytesIO(raw)))
    monkeypatch.setattr(drafts, "_generate", lambda *a: pytest.fail("unexpected call"))
    assert drafts.main(["update", "--use-assistant", "--token-file", "unused"]) == 2
    output = capsys.readouterr()
    assert not output.out and output.err.startswith("Invalid private records.")


@pytest.mark.parametrize("before,after,expected", [
    ("800", "799.96", "-0.01%"), ("1.20", "0", "-100.00%"), ("3", "4", "+33.33%"),
    ("3", "3", "(0.00%)"), ("10000", "10000.01", "increase under 0.01%"),
])
def test_local_decimal_math(before, after, expected):
    assert expected in drafts._change(dict(currency="GBP", before=before, after=after))[-1]


def test_setup_exposes_offline_draft_without_running_a_gateway(tmp_path):
    setup(tmp_path)
    launcher = tmp_path / "kavach"
    result = subprocess.run([launcher, "draft", "reminder"],
                            input=json.dumps(RECORD), text=True, capture_output=True, check=True)
    assert "Dear Alex Example," in result.stdout and "25.00%" in result.stdout
    assert "Office: North wing" in result.stdout and not result.stderr


def test_only_public_wording_uses_an_approved_cloud_template(tmp_path, monkeypatch):
    from tests.test_assist_cloud import CHAT, MODEL, answer, connected, user
    import os

    prompts = [drafts.public_instruction(kind) for kind in drafts._STYLES]
    if "KAVACH_TEST_COMPACT_DIR" in os.environ:
        monkeypatch.setenv("KAVACH_ASSIST_NER_DIR", os.environ["KAVACH_TEST_COMPACT_DIR"])
    with connected(tmp_path, monkeypatch, extra_templates=prompts) as (api, auth, captures, replies, _):
        headers = {**auth(), "X-Kavach-Agent": "1"}
        for prompt in prompts:
            replies.append(answer(OPENING + "\n" + CLOSING))
            result = api.post(CHAT, headers=headers, json={"model": MODEL, "messages": [user(prompt)]})
            assert result.status_code == 200
            assert result.json()["kavach_verification"]["state"] == "masked"
            returned = result.json()["choices"][0]["message"]["content"]
            assert drafts._wording(returned, generated=True) == (OPENING, CLOSING)
            body = json.loads(captures[-1].content)
            assert body["messages"][1:] == [user(prompt)] and body["provider"]["zdr"]
            assert body["provider"]["allow_fallbacks"] is False
        extra = prompts[0] + " " + RECORD["recipient"]
        blocked = api.post(CHAT, headers=headers, json={"model": MODEL, "messages": [user(extra)]})
        assert blocked.status_code == 422 and len(captures) == len(prompts)


def test_invalid_last_record_never_sends_or_prints_first(monkeypatch, capsys):
    data = json.dumps([RECORD, dict(RECORD, recipient="")]).encode()
    monkeypatch.setattr("sys.stdin", TextIOWrapper(BytesIO(data)))
    monkeypatch.setattr(drafts, "_generate", lambda *a: pytest.fail("unexpected call"))
    assert drafts.main(["update", "--use-assistant", "--token-file", "unused"]) == 2
    output = capsys.readouterr()
    assert not output.out and RECORD["recipient"] not in output.err


def test_generated_sentences_can_share_a_line_but_must_be_exactly_two():
    pair = f"{OPENING} {CLOSING}"
    assert drafts._wording(pair, generated=True) == (OPENING, CLOSING)
    for value, generated in ((pair, False), (pair + " Extra text.", True), (pair + " 77", True)):
        with pytest.raises(ValueError):
            drafts._wording(value, generated=generated)


def test_export_literal_public_policy_templates_without_private_input(tmp_path, monkeypatch):
    from kavach_prerouter.assist_policy import AssistPolicy

    monkeypatch.delenv("KAVACH_ASSIST_NER_DIR", raising=False)
    monkeypatch.delenv("KAVACH_ASSIST_GLINER_DIR", raising=False)
    result = command("--templates", data=RECORD)
    assert result.returncode == 0 and not result.stderr
    templates = json.loads(result.stdout)
    assert templates == [drafts.public_instruction(kind) for kind in ("update", "reminder", "confirmation")]
    path = tmp_path / "policy"
    path.write_text(json.dumps(dict(schema_version=1, applications=["desk"], local_model="demo",
                                    cloud=dict(model="example/model", provider="fixture", applications=["desk"],
                                               templates=templates))))
    path.chmod(0o600)
    assert AssistPolicy.load(path).templates == tuple([text] for text in templates)
    assert command("update", "--templates").returncode == command("--generate").returncode == 2


def test_csv_and_json_render_identical_drafts_from_one_public_request(monkeypatch, capsys):
    calls = []

    def generate(_, prompt):
        calls.append(prompt)
        return f"{OPENING}\n{CLOSING}"

    monkeypatch.setattr(drafts, "_generate", generate)
    records = [{"recipient": f"Fixture, {i}", "facts": {"Office": f'Suite "{i}"'}, "change": RECORD["change"]}
               for i in range(1000)]
    csv = ("\ufeffrecipient,Office,before,currency,after\r\n"
           + "".join(f'"Fixture, {i}","Suite ""{i}""",80000,INR,100000\r\n' for i in range(1000)))
    monkeypatch.setattr("sys.stdin", TextIOWrapper(BytesIO(csv.encode())))
    assert drafts.main(["update", "--csv", "--use-assistant", "--token-file", "unused"]) == 0
    result = capsys.readouterr()
    assert not result.err and len(json.loads(result.out)) == len(records)
    assert calls == [drafts.public_instruction("update")]
    monkeypatch.setattr("sys.stdin", TextIOWrapper(BytesIO(json.dumps(records).encode())))
    assert drafts.main(["update", "--use-assistant", "--token-file", "unused"]) == 0
    assert capsys.readouterr().out == result.out
    assert calls == [drafts.public_instruction("update")] * 2


@pytest.mark.parametrize("data", [
    "", "recipient,Task", "Task\nWrite", "recipient,Task\nA,x\nB", "recipient,Task\nA,x,y",
    "recipient,Field,field\nA,x,y", "recipient,before,after\nA,1,2", "recipient,Currency\nA,GBP",
    "recipient,currency,before,after\nA,USD,0,1", 'recipient,Title\nA,"unclosed',
    'recipient,Title\nA,"two\nlines"', "recipient,Task\n" + "A,x\n" * 1001,
])
def test_invalid_csv_batches_have_no_partial_output_or_model_calls(data, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", TextIOWrapper(BytesIO(data.encode())))
    monkeypatch.setattr(drafts, "_generate", lambda *a: pytest.fail("unexpected call"))
    assert drafts.main(["reminder", "--csv", "--use-assistant", "--token-file", "unused"]) == 2
    output = capsys.readouterr()
    assert not output.out and output.err.startswith("Invalid private records")
