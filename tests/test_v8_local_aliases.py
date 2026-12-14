"""Only the opt-in local provider gets the shorter typed references."""
import json
import re

import httpx
import pytest

from kavach_prerouter.assist_policy import AssistPolicy
from kavach_prerouter.codex_privacy import PROMPT_INSTRUCTIONS
from kavach_prerouter.errors import GatewayError
from kavach_prerouter.protection import TOKEN
from tests.test_assist_cloud import CHAT, MODEL, SUBMIT, connected, prepare, user
from tests.test_assist_sdk import EMAIL, assist, captured, credential


def test_local_references_never_replace_vault_tokens_for_clients(tmp_path):
    with assist(tmp_path, local_semantic_aliases=True) as (url, key, ledger, provider), httpx.Client(
        base_url=url, trust_env=False,
    ) as client:
        def ask(prompt, reveal=True):
            headers = {"Authorization": "Bearer " + credential(key, ledger, reveal=reveal)}
            return client.post(CHAT, headers=headers, json={"model": MODEL, "messages": [user(prompt)]})

        assert ask("List schedule options.").status_code == 200
        assert captured(provider)["messages"][0]["content"] == PROMPT_INSTRUCTIONS
        prompt = "Contact: " + EMAIL
        for reveal in (False, True):
            reply = ask(prompt, reveal)
            assert reply.status_code == 200
            sent = captured(provider)["messages"][-1]["content"]
            assert re.fullmatch(r"Contact: \[EMAIL_1_[0-9a-f]{8}\]", sent)
            assert EMAIL not in sent and "[EMAIL_" not in reply.text
            text = reply.json()["choices"][0]["message"]["content"]
            if reveal:
                assert text == prompt
            else:
                assert TOKEN.search(text) and EMAIL not in reply.text
        provider.forced_text = sent.replace("EMAIL", "PHONE")
        assert ask(prompt).status_code == 502


def test_local_setting_never_changes_either_openrouter_route(tmp_path, monkeypatch):
    with connected(tmp_path, monkeypatch, reviewed=True, local_semantic_aliases=True) as (api, auth, calls, _, _):
        prompt = "Contact: " + EMAIL
        owner = auth()
        answer = api.post(CHAT, headers=owner, json={"model": MODEL, "messages": [user(prompt)]})
        assert answer.status_code == 200
        held = api.post(SUBMIT, headers=owner, json={"model": MODEL, "prompt": prompt})
        _, _, wire = prepare(api, auth(actor="reviewer", reviewer=True), held)
        assert len(calls) == 1
        for body in (calls[0].content, wire):
            assert EMAIL.encode() not in body and b"[EMAIL_" not in body and TOKEN.search(body.decode())
            assert json.loads(body)["messages"][0]["content"] == PROMPT_INSTRUCTIONS


def test_local_alias_option_requires_boolean(tmp_path):
    path = tmp_path / "policy.json"
    path.write_text(json.dumps(dict(schema_version=1, applications=["desk"], local_model="local",
                                    local_semantic_aliases=1)))
    path.chmod(0o600)
    with pytest.raises(GatewayError, match="invalid_assist_policy"):
        AssistPolicy.load(path)
