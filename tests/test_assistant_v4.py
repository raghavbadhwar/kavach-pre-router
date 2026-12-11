"""Cross-layer V4 checks. Only synthetic documents and simulated destinations."""

import hashlib
import json
import os
import re

import httpx
import pytest

from kavach_prerouter.protection import TOKEN
from kavach_prerouter.receipts import verify
from tests.test_assist_cloud import CHAT, MODEL, SUBMIT, answer, connected, prepare, user
from tests.test_assist_sdk import EMAIL, OTHER, assist, captured, credential


def test_aliases_are_wire_only_and_receipt_binds_exact_provider_request(tmp_path, monkeypatch):
    with connected(tmp_path, monkeypatch, semantic_aliases=True) as (api, auth, captures, replies, _):
        owner = auth()
        prompt = f"Contact: {EMAIL}"
        request = {"model": MODEL, "messages": [user(prompt)]}
        result = api.post(CHAT, headers=owner, json=request)
        assert result.status_code == 200, result.text
        raw = captures[0].content
        assert EMAIL.encode() not in raw and b"KAVACH_" not in raw
        alias = json.loads(raw)["messages"][1]["content"].split()[-1]
        assert re.fullmatch(r"\[EMAIL_1_[a-f0-9]{8}\]", alias)
        response = result.json()
        message = response["choices"][0]["message"]
        assert TOKEN.search(message["content"]) and alias not in result.text
        receipt = response["kavach_verification"]["receipt"]
        key = api.get("/internal/v1/assist/receipt-key", headers=owner).json()["public_key"]
        assert verify(receipt, key, request_bytes=raw, reply_bytes=message["content"].encode())
        assert not verify(receipt, key, request_bytes=raw + b" ", reply_bytes=message["content"].encode())
        history = [user(prompt), message, user("Make it shorter.")]
        again = api.post(CHAT, headers=owner, json={"model": MODEL, "messages": history})
        assert again.status_code == 200, again.text
        assert alias.encode() in captures[1].content
        replies.append(answer(alias.replace("EMAIL", "PHONE")))
        assert api.post(CHAT, headers=owner, json=request).status_code == 502
        replies.append(answer(message["content"]))
        assert api.post(CHAT, headers=owner, json=request).status_code == 502


def test_review_correction_retires_original_and_is_scope_bound(tmp_path, monkeypatch):
    with connected(tmp_path, monkeypatch, reviewed=True, context_memory=True) as (api, auth, captures, _, _):
        owner, reviewer = auth(), auth(actor="reviewer", reviewer=True, reveal=True)
        ordinary = auth(actor="reviewer", reviewer=True)
        value = "quasarvale"
        prompt = f"Summarize {value} for tomorrow."
        def submit(token):
            return api.post(SUBMIT, headers=token, json={"model": MODEL, "prompt": prompt})

        path, approval, wire = prepare(api, ordinary, submit(owner))
        assert value.encode() in wire
        correction = {"terms": [value], "version": approval["version"]}
        assert api.post(path + "/correct", headers=ordinary, json=correction).status_code == 403
        assert api.post(path + "/correct", headers=reviewer, json=correction | {"terms": ["not in document"]}).status_code == 422
        fixed = api.post(path + "/correct", headers=reviewer, json=correction)
        assert fixed.status_code == 200 and fixed.json()["state"] == "corrected"
        assert value not in fixed.text and value.encode() not in (tmp_path / "vault.sqlite").read_bytes()
        assert api.post(path + "/approve", headers=reviewer, json=approval).status_code == 409
        _, _, next_wire = prepare(api, ordinary, submit(owner))
        assert value.encode() not in next_wire and TOKEN.search(next_wire.decode())
        _, _, other_wire = prepare(api, ordinary, submit(auth(actor="someone-else")))
        assert value.encode() in other_wire
        assert not captures


def test_ordered_reply_rejects_dropped_swapped_and_added_placeholders(tmp_path):
    with assist(tmp_path, ordered_reply=True) as (url, key, ledger, provider), httpx.Client(base_url=url) as api:
        owner = {"Authorization": "Bearer " + credential(key, ledger, reveal=True)}
        body = {"model": MODEL, "messages": [user(f"Compare {EMAIL} with {OTHER}.")]}
        first = api.post(CHAT, headers=owner, json=body)
        assert first.status_code == 200
        first_token, second_token = TOKEN.findall(captured(provider)["messages"][1]["content"])
        for text in (first_token, second_token + first_token, first_token * 2 + second_token):
            provider.forced_text = text
            invalid = api.post(CHAT, headers=owner, json=body)
            assert invalid.status_code == 502 and EMAIL not in invalid.text


def test_default_summary_reports_omissions_and_signs_only_masked_reply(tmp_path):
    with assist(tmp_path) as (url, key, ledger, provider), httpx.Client(base_url=url) as api:
        owner = {"Authorization": "Bearer " + credential(key, ledger, reveal=True)}
        body = {"model": MODEL, "input": f"Summarize {EMAIL}."}
        result = api.post("/v1/responses", headers=owner, json=body).json()
        details = result["kavach_verification"]
        wire = provider.requests[0]["body"]
        assert details["receipt"]["request_sha256"] == hashlib.sha256(wire).hexdigest()
        masked = json.loads(wire)["messages"][1]["content"]
        assert details["receipt"]["reply_sha256"] == hashlib.sha256(masked.encode()).hexdigest()
        assert details["state"] == "restored" and EMAIL not in json.dumps(details)
        provider.forced_text = "Summary complete."
        summary = api.post("/v1/responses", headers=owner, json=body).json()
        assert summary["kavach_verification"]["placeholders"]["omitted"] == 1


def test_context_memory_applies_across_document_and_turns(tmp_path):
    with assist(tmp_path, context_memory=True) as (url, key, ledger, provider), httpx.Client(base_url=url) as api:
        owner = {"Authorization": "Bearer " + credential(key, ledger, reveal=True)}
        value = "quasarvale"
        result = api.post("/internal/v1/assist/document", headers=owner,
                          data={"model": MODEL, "purpose": "assistants", "prompt": f"Check {value}."},
                          files={"file": ("note.txt", f"Confidential alias is {value}.", "text/plain")})
        assert result.status_code == 200, result.text
        assert value.encode() not in provider.requests[-1]["body"]
        follow = api.post(CHAT, headers=owner, json={"model": MODEL, "messages": [user(f"Repeat {value}.")]})
        assert follow.status_code == 200 and value in follow.text
        assert value.encode() not in provider.requests[-1]["body"]


def test_reviewed_alias_dispatch_matches_staged_bytes(tmp_path, monkeypatch):
    with connected(tmp_path, monkeypatch, semantic_aliases=True, reviewed=True) as (api, auth, captures, _, _):
        submitter, reviewer = auth(reveal=True), auth(reviewer=True, actor="b")
        held = api.post(SUBMIT, headers=submitter, json={"model": MODEL, "prompt": f"Please email {EMAIL}."})
        path, approval, wire = prepare(api, reviewer, held)
        assert b"[EMAIL_" in wire and EMAIL.encode() not in wire
        api.post(path + "/approve", headers=reviewer, json=approval).raise_for_status()
        reply = api.post(path + "/assist-dispatch", headers=submitter, json=approval)
        assert reply.status_code == 200 and EMAIL in reply.text
        assert captures[0].content == wire


def test_ner_does_not_silently_downgrade(tmp_path, monkeypatch):
    from kavach_prerouter.errors import GatewayError
    monkeypatch.delenv("KAVACH_ASSIST_NER_DIR", raising=False)
    with pytest.raises(GatewayError, match="local_ner_unavailable"), connected(tmp_path, monkeypatch, ner=True):
        pytest.fail("server started without mandatory model")


def test_actual_hybrid_ner_request_and_generated_answer(tmp_path, monkeypatch):
    directory = os.getenv("KAVACH_TEST_NER_DIR")
    if not directory:
        pytest.skip("optional pinned model is not staged")
    monkeypatch.setenv("KAVACH_ASSIST_NER_DIR", directory)
    with connected(tmp_path, monkeypatch, reviewed=True, ner=True) as (api, auth, captures, replies, _):
        submitter, reviewer = auth(), auth(reviewer=True, actor="b")
        prompt = "Alice Turner met Martin Hale in London. Send a summary to " + EMAIL
        held = api.post(SUBMIT, headers=submitter, json={"model": MODEL, "prompt": prompt})
        path, approval, wire = prepare(api, reviewer, held)
        assert all(term.encode() not in wire for term in ("Alice", "Turner", "Martin", "Hale", "London", EMAIL))
        api.post(path + "/approve", headers=reviewer, json=approval).raise_for_status()
        replies.append(answer("Alice Turner lives in London."))
        response = api.post(path + "/assist-dispatch", headers=submitter, json=approval)
        assert response.status_code == 200 and captures[0].content == wire
        assert "London" not in response.text and "Turner" not in response.text
