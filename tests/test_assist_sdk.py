"""End-to-end assist contracts through the OpenAI SDK and loopback provider."""

import json
from contextlib import contextmanager

import httpx
from evaluation.harness import gateway, sdk
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.revocations import Revocations
from kavach_prerouter.security import Scope, TOKEN, issue_token


MODEL = "kavach-private"
EMAIL = "avery.fixture@example.invalid"
OTHER = "riley.fixture@example.invalid"


@contextmanager
def assist(tmp_path, **settings):
    ledger = Revocations.initialize(tmp_path / "revocations.sqlite")
    policy = tmp_path / "assist-policy.json"
    policy.write_text(json.dumps({"schema_version": 1, "local_model": "kavach-echo",
                                  "applications": ["personal"], **settings}))
    policy.chmod(0o600)
    env = {"KAVACH_PROFILE": "high-assurance", "KAVACH_REVOCATION_DB": str(ledger.path),
           "KAVACH_ASSIST_POLICY_FILE": str(policy)}
    try:
        with fixture_provider() as local, gateway(tmp_path, local, extra_env=env) as (url, key, _):
            yield url, key, ledger, local
    finally:
        ledger.close()


def credential(key, ledger, *, actor="alice", application="personal", reveal=False, tenant="tenant-a"):
    scope = Scope(tenant, "matter-a", "session-a", policy="ONPREM_ONLY", domain="privacy", task="assist",
                  actor=actor, application=application,
                  capabilities=frozenset({"submit", "reveal"} if reveal else {"submit"}))
    return issue_token(key, scope, revocations=ledger)


def message(text):
    return {"role": "user", "content": text}


def captured(provider):
    record = provider.requests[-1]
    assert record["path"] == "/v1/chat/completions"
    payload = json.loads(record["body"])
    assert payload["model"] == "kavach-echo"
    return payload


def wire_token(provider, secret=EMAIL):
    body = provider.requests[-1]["body"]
    assert secret.encode() not in body
    tokens = TOKEN.findall(body.decode())
    assert tokens
    return tokens[0]


def test_sdk_chat_and_responses_restore_only_with_reveal(tmp_path):
    with assist(tmp_path) as (url, key, ledger, local):
        source = f"Please repeat my contact email {EMAIL}."
        for reveal in (False, True):
            auth = credential(key, ledger, reveal=reveal)
            with sdk(url, auth) as client:
                chat = client.chat.completions.create(model=MODEL, messages=[message(source)])
                text = chat.choices[0].message.content
                assert chat.object == "chat.completion"
                assert chat.kavach_verification["state"] == ("restored" if reveal else "masked")
                token = wire_token(local)
                assert (EMAIL in text) is reveal
                assert (token in text) is not reveal
                assert captured(local)["stream"] is False

                response = client.responses.create(model=MODEL, input=source)
                assert response.object == "response"
                assert response.kavach_verification["state"] == ("restored" if reveal else "masked")
                token = wire_token(local)
                assert (EMAIL in response.output_text) is reveal
                assert (token in response.output_text) is not reveal
                captured(local)


def test_operational_labels_do_not_split_private_values_or_corrupt_echoes(tmp_path):
    with assist(tmp_path) as (url, key, ledger, local):
        with sdk(url, credential(key, ledger, reveal=True)) as client:
            for source, secret in (
                ('Station AMBER. Patient name: "R. Linden". Follow-up in 4 days.', "R. Linden"),
                ("MRN: BXT-5JMZ-28L. Echo BXT-5JMZ-28L. Station AMBER. Follow-up in 4 days.", "BXT-5JMZ-28L"),
            ):
                response = client.chat.completions.create(model=MODEL, messages=[message(source)])
                assert response.choices[0].message.content == source
                wire_token(local, secret)
                wire = captured(local)["messages"][-1]["content"]
                assert "Station AMBER." in wire
                if "Patient name" in source:
                    assert 'Patient name: "<KAVACH_' in wire and "Linden" not in wire


def test_sdk_buffered_streams_protect_wire_and_restore_after_completion(tmp_path):
    with assist(tmp_path) as (url, key, ledger, local):
        auth = credential(key, ledger, reveal=True)
        source = f"Repeat {EMAIL}."
        with sdk(url, auth) as client:
            chat = client.chat.completions.create(model=MODEL, messages=[message(source)], stream=True)
            text = "".join(choice.delta.content or "" for chunk in chat for choice in chunk.choices)
            assert EMAIL in text
            assert not TOKEN.search(text)
            wire_token(local)
            assert captured(local)["stream"] is False
            events = client.responses.create(model=MODEL, input=source, stream=True)
            text = "".join(event.delta for event in events if event.type == "response.output_text.delta")
            assert EMAIL in text
            assert not TOKEN.search(text)
            wire_token(local)
            assert captured(local)["stream"] is False


def test_history_reuses_tokens_and_rejects_unknown_or_foreign_tokens(tmp_path):
    with assist(tmp_path) as (url, key, ledger, local), httpx.Client(base_url=url, trust_env=False) as api:
        def headers(**kwargs):
            return {"Authorization": "Bearer " + credential(key, ledger, **kwargs)}

        def post(auth, messages):
            return api.post("/v1/chat/completions", headers=auth, json={"model": MODEL, "messages": messages})

        alice = headers()
        first = post(alice, [message(f"My contact is {EMAIL}.")])
        assert first.status_code == 200, first.text
        token = wire_token(local)
        assert token in first.json()["choices"][0]["message"]["content"]
        history = [message(f"My contact is {EMAIL}."),
                   {"role": "assistant", "content": f"Your contact is {token}."},
                   message(f"Repeat {EMAIL}.")]
        again = post(alice, history)
        assert again.status_code == 200, again.text
        body = local.requests[-1]["body"].decode()
        assert EMAIL not in body
        assert set(TOKEN.findall(body)) == {token}
        assert body.count(token) >= 2

        responses = api.post("/v1/responses", headers=alice, json={"model": MODEL, "input": history})
        assert responses.status_code == 200, responses.text
        body = local.requests[-1]["body"].decode()
        assert EMAIL not in body
        assert set(TOKEN.findall(body)) == {token}

        # A different authenticated identity must neither reuse nor resolve Alice's token.
        other = headers(actor="bob")
        isolated = post(other, [message(f"My contact is {EMAIL}.")])
        assert isolated.status_code == 200, isolated.text
        assert wire_token(local) != token
        before = len(local.requests)
        for auth, bad in ((alice, "<KAVACH_" + "0" * 32 + ">"), (other, token)):
            result = post(auth, [message("Hello"), {"role": "assistant", "content": bad}, message("Continue")])
            assert 400 <= result.status_code < 500, result.text
            assert bad not in result.text
            assert len(local.requests) == before


def test_wrong_application_and_agent_reveal_never_reach_provider(tmp_path):
    with assist(tmp_path) as (url, key, ledger, local), httpx.Client(base_url=url, trust_env=False) as api:
        payload = {"model": MODEL, "messages": [message(f"Repeat {EMAIL}.")]}
        for auth, extra in ((credential(key, ledger, application="other"), {}),
                            (credential(key, ledger, reveal=True), {"X-Kavach-Agent": "1"})):
            reply = api.post("/v1/chat/completions", headers={"Authorization": "Bearer " + auth, **extra}, json=payload)
            assert 400 <= reply.status_code < 500, reply.text
            assert not local.requests


def test_document_endpoint_masks_file_and_prompt_then_returns_chat_reply(tmp_path):
    with assist(tmp_path) as (url, key, ledger, local), httpx.Client(base_url=url, trust_env=False) as api:
        for reveal in (False, True):
            auth = credential(key, ledger, reveal=reveal)
            reply = api.post("/internal/v1/assist/document", headers={"Authorization": "Bearer " + auth},
                             data={"purpose": "assistants", "model": MODEL, "prompt": f"Repeat {OTHER}."},
                             files={"file": ("private.txt", f"Contact {EMAIL}.", "text/plain")})
            assert reply.status_code == 200, reply.text
            result = reply.json()
            assert result["object"] == "chat.completion"
            assert result["kavach_verification"]["state"] == ("restored" if reveal else "masked")
            text = result["choices"][0]["message"]["content"]
            assert (EMAIL in text) is reveal and (OTHER in text) is reveal
            payload = captured(local)
            body = local.requests[-1]["body"]
            assert EMAIL.encode() not in body and OTHER.encode() not in body
            assert b"private.txt" not in body
            assert len(set(TOKEN.findall(body.decode()))) == 2
            assert payload["stream"] is False
