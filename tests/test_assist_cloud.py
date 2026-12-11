"""Exercise authorized releases through the gateway and actual OpenRouter serializer."""

from contextlib import contextmanager
import json

from fastapi.testclient import TestClient
import httpx
import pytest

from evaluation.harness import create_keys
from kavach_prerouter.app import create_app
from kavach_prerouter.connected_provider import ConnectedProvider
from kavach_prerouter.protection import TOKEN
from kavach_prerouter.revocations import Revocations
from kavach_prerouter.security import Scope, issue_token

MODEL = "kavach-private"
CHAT = "/v1/chat/completions"
PROMPT = "Draft a note for Saffron Elm about USD 28471."
TOOL = {"type": "function", "function": {"name": "lookup", "parameters": {
    "type": "object", "properties": {"value": {"type": "string"}},
    "required": ["value"], "additionalProperties": False,
}}}


def user(text):
    return {"role": "user", "content": text}


def answer(text):
    return {"role": "assistant", "content": text}


@contextmanager
def connected(tmp_path, monkeypatch, *, decider=False):
    key = create_keys(tmp_path)
    ledger = Revocations.initialize(tmp_path / "ledger.sqlite")
    policy = tmp_path / "policy"
    policy.write_text(json.dumps({
        "schema_version": 1, "local_model": "echo", "applications": ["desk", "internal"],
        "tools": ["lookup"], "hold_terms": ["privileged"], "private_terms": ["Orchid"],
        "decider": decider, "cloud": {
            "applications": ["desk"], "model": "example/fixture", "provider": "example",
            "templates": ["Draft a note for {private} about {private}.", "Make it shorter.",
                          "Summarize this.", "Contact: {private}", "Lookup {private}", "Status: {private}"],
        },
    }))
    policy.chmod(0o600)
    for name, filename in (("GATEWAY_SIGNING_KEY_FILE", "signing.key"), ("STORAGE_KEY_FILE", "storage.key"),
                           ("DB", "vault.sqlite"), ("REVOCATION_DB", "ledger.sqlite"), ("ASSIST_POLICY_FILE", "policy")):
        monkeypatch.setenv("KAVACH_" + name, str(tmp_path / filename))
    monkeypatch.setenv("KAVACH_PROFILE", "high-assurance")
    captures = []
    replies = []

    def handle(request):
        captures.append(request)
        body = json.loads(request.content)
        text = body["messages"][-1]["content"]
        message = replies.pop(0) if replies else answer("Reply to " + text)
        reason = "tool_calls" if "tool_calls" in message else "stop"
        return httpx.Response(200, json={"choices": [{"message": message, "finish_reason": reason}],
                                         "debug": "upstream-private"})

    provider = ConnectedProvider("test-key", "example", "example/fixture")
    provider._client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    monkeypatch.setattr(ConnectedProvider, "from_env", staticmethod(lambda: provider))

    def auth(*, reveal=False, app="desk", actor="a"):
        scope = Scope("tenant", "matter", "session", policy="CLOUD_ALLOWED", domain="privacy", task="assist",
                      actor=actor, application=app, capabilities=frozenset({"submit", "reveal"} if reveal else {"submit"}))
        return {"Authorization": "Bearer " + issue_token(key, scope, revocations=ledger)}
    try:
        with TestClient(create_app()) as api:
            yield api, auth, captures, replies, policy
    finally:
        ledger.close()


def test_exact_release_restored_reply_and_bound_history(tmp_path, monkeypatch):
    with connected(tmp_path, monkeypatch) as (api, auth, captures, replies, policy):
        token = auth(reveal=True)
        first = api.post(CHAT, headers=token, json={"model": MODEL, "messages": [user(PROMPT)]})
        assert first.status_code == 200, first.text
        message = first.json()["choices"][0]["message"]
        assert message == answer("Reply to " + PROMPT)
        assert "upstream-private" not in first.text
        sent = json.loads(captures[0].content)["messages"][-1]["content"]
        assert TOKEN.sub("X", sent) == "Draft a note for X about X."
        history = [user(PROMPT), message, user("Make it shorter.")]
        second = api.post(CHAT, headers=token, json={"model": MODEL, "messages": history})
        assert second.status_code == 200, second.text
        assert json.loads(captures[-1].content)["messages"][-2] == answer("Reply to " + sent)
        for capture in captures:
            assert all(secret not in capture.content for secret in (b"Saffron", b"28471"))
            assert capture.headers["authorization"] == "Bearer test-key"
        history[1] = answer("Changed private source")
        assert api.post(CHAT, headers=token, json={"model": MODEL, "messages": history}).status_code == 422
        assert len(captures) == 2


def test_policy_held_invalid_and_changed_requests_never_dispatch(tmp_path, monkeypatch):
    with connected(tmp_path, monkeypatch) as (api, auth, captures, _, policy):
        for text in ("An unrelated private task.", "Draft a note for X about privileged content.",
                     "Lookup <KAVACH_" + "0" * 32 + ">"):
            result = api.post(CHAT, headers=auth(), json={"model": MODEL, "messages": [user(text)]})
            assert result.status_code == 422
        payload = {"model": MODEL, "messages": [user(PROMPT)]}
        assert api.post(CHAT, headers=auth(app="internal"), json=payload).status_code == 403
        for extra in ({"store": True}, {"metadata": {"more": "unapproved"}}, {"model": "other"}):
            assert api.post(CHAT, headers=auth(), json=payload | extra).status_code == 400
        policy.write_text("{}")
        assert api.post(CHAT, headers=auth(), json=payload).status_code == 409
        assert not captures


def test_documents_and_new_provider_identifiers(tmp_path, monkeypatch):
    with connected(tmp_path, monkeypatch) as (api, auth, captures, replies, _):
        replies.append(answer("Private Orchid and response@example.invalid"))
        response = api.post("/internal/v1/assist/document", headers=auth(),
                            files={"file": ("private.txt", "Contact: Blue Elm", "text/plain")},
                            data={"model": MODEL, "prompt": "Summarize this.", "purpose": "assistants"})
        assert response.status_code == 200, response.text
        assert b"Blue Elm" not in captures[0].content and b"private.txt" not in captures[0].content
        assert "Orchid" not in response.text and "response@example" not in response.text
        replies.append(answer("<KAVACH_" + "a" * 32 + ">"))
        reply = api.post(CHAT, headers=auth(reveal=True), json={"model": MODEL, "messages": [user(PROMPT)]})
        assert reply.status_code == 502
        assert "KAVACH_" not in reply.text


def test_tool_arguments_and_outputs_are_rechecked_and_ids_replaced(tmp_path, monkeypatch):
    with connected(tmp_path, monkeypatch) as (api, auth, captures, replies, _):
        headers = auth()
        payload = {"model": MODEL, "tools": [TOOL], "messages": [user("Lookup Blue Elm")]}
        def call(name):
            return {"role": "assistant", "content": None, "tool_calls": [
                {"type": "function", "id": "call_provider", "function": {
                    "name": name, "arguments": json.dumps({"value": "Lookup fixture@example.invalid"})}}
            ]}
        replies.append(call("lookup"))
        result = api.post(CHAT, headers=headers, json=payload)
        assert result.status_code == 200, result.text
        assert "fixture@example" not in result.text and "call_provider" not in result.text
        assistant = result.json()["choices"][0]["message"]
        assistant["tool_calls"][0]["id"] = "private_correlation_id"
        payload["messages"].extend([assistant, {"role": "tool", "tool_call_id": "private_correlation_id",
                                               "content": "Status: Confidential result"}])
        reply = api.post(CHAT, headers=headers, json=payload)
        assert reply.status_code == 200, reply.text
        for secret in (b"private_correlation_id", b"Blue Elm", b"Confidential result"):
            assert secret not in captures[-1].content
        replies.append(call("unapproved"))
        assert api.post(CHAT, headers=headers, json=payload).status_code == 502
        assert api.post(CHAT, headers=auth(reveal=True), json=payload).status_code == 403
        payload["tools"] = [{"type": "function", "function": {"name": "unapproved"}}]
        assert api.post(CHAT, headers=headers, json=payload).status_code == 403
        assert len(captures) == 3


@pytest.mark.parametrize("choice,expected", [("a", 200), ("b", 422), ("c", 422)])
def test_local_decider_can_veto_but_never_expand_policy(tmp_path, monkeypatch, choice, expected):
    from kavach_prerouter.security import Sender
    decisions = []

    async def decide(self, scope, method, path, **kwargs):
        assert path == "/v1/decisions" and kwargs["backend"] == "privacy-decider"
        decisions.append(kwargs["json"])
        probabilities = {key: float(key == choice) for key in "abc"}
        return httpx.Response(200, json={"answers": {"privacy": {
            "type": "choice", "choice": choice, "probabilities": probabilities,
        }}})
    monkeypatch.setattr(Sender, "request", decide)
    with connected(tmp_path, monkeypatch, decider=True) as (api, auth, captures, _, policy):
        for prompt, status in (("Unapproved", 422), (PROMPT, expected)):
            reply = api.post(CHAT, headers=auth(), json={"model": MODEL, "messages": [user(prompt)]})
            assert reply.status_code == status, reply.text
        assert len(decisions) == 1 and "Saffron" not in json.dumps(decisions)
        assert len(captures) == int(expected == 200)
