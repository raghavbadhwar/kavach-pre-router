"""Check buffered, verified task streaming through strict SDK readers."""

import base64
import hashlib
import json

import httpx
from openai import OpenAI
from pydantic import BaseModel

from evaluation.harness import gateway
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.revocations import Revocations
from kavach_prerouter.security import Scope, issue_token


MODEL = "kavach-echo"
SOURCE = "Net monthly income: INR 8000. Existing payment: INR 1000. Proposed payment: INR 2300."
REFERENCE = "qualified.socket@example.invalid"
ANSWER = {"currency": "INR", "total_payment": 3300, "remaining_income": 4700}


class VerifiedAnswer(BaseModel):
    currency: str
    total_payment: int
    remaining_income: int
    reference: str


def config(ledger):
    return {"KAVACH_PROFILE": "high-assurance", "KAVACH_REVOCATION_DB": str(ledger.path)}


def token(key, ledger, actor, *capabilities):
    return issue_token(key, Scope(
        "tenant-a", "matter-a", "session-a", domain="banking",
        task="affordability", actor=actor, capabilities=frozenset(capabilities),
    ), revocations=ledger)


def test_verified_chat_and_responses_stream_ingest_a_single_nonstream_model_answer(tmp_path):
    ledger = Revocations.initialize(tmp_path / "revocations.sqlite")
    with fixture_provider() as local:
        # The synthetic model returns a complete but wrong result.
        local.forced_text = '{"currency":"INR","total_payment":3300,"remaining_income":9999}'
        with gateway(tmp_path, local, extra_env=config(ledger)) as (url, key, _):
            auth = token(key, ledger, "caller", "submit", "reveal")
            source = f"{SOURCE} Reference: {REFERENCE}."
            headers = []
            with OpenAI(base_url=url + "/v1", api_key=auth, max_retries=0, http_client=httpx.Client(
                trust_env=False, event_hooks={"response": [lambda reply: headers.append(reply.headers)]},
            )) as api:
                messages = [{"role": "user", "content": source}]
                with api.chat.completions.create(model=MODEL, messages=messages, stream=True) as chat:
                    chunks = [choice.delta.content or "" for chunk in chat for choice in chunk.choices]
                expected = {**ANSWER, "reference": REFERENCE}
                assert json.loads("".join(chunks)) == expected

                with api.chat.completions.stream(model=MODEL, messages=messages,
                                                 response_format=VerifiedAnswer) as chat:
                    list(chat)
                    result = chat.get_final_completion()
                assert result.choices[0].message.parsed.model_dump() == expected

                with api.responses.stream(model=MODEL, input=source, text_format=VerifiedAnswer) as responses:
                    parts = [event.delta for event in responses if event.type == "response.output_text.delta"]
                    result = responses.get_final_response()
                assert json.loads("".join(parts)) == expected
                assert result.output_parsed.model_dump() == expected

            assert len(headers) == 3
            assert all(header["X-Kavach-Verification"] == "buffered-locally-corrected" for header in headers)
            assert len(local.requests) == 3
            for record in local.requests:
                assert json.loads(record["body"])["stream"] is False
                assert REFERENCE.encode() not in record["body"]


def test_reviewed_stream_dispatches_exact_approved_nonstream_wire(tmp_path):
    ledger = Revocations.initialize(tmp_path / "revocations.sqlite")
    with fixture_provider() as local:
        local.forced_text = json.dumps(ANSWER)
        with gateway(tmp_path, local, extra_env=config(ledger)) as (url, key, _), httpx.Client(
            base_url=url, trust_env=False,
        ) as client:
            submit = {"Authorization": "Bearer " + token(key, ledger, "caller", "submit")}
            review = {"Authorization": "Bearer " + token(key, ledger, "reviewer", "review")}
            request = {"model": MODEL, "stream": True, "messages": [{"role": "user", "content": "Unknown note."}]}
            held = client.post("/v1/chat/completions", headers=submit, json=request)
            assert held.status_code == 202 and not local.requests
            base = "/internal/v1/reviews/" + held.json()["review_id"]
            staged = client.put(base, headers=review, json={"version": 1, "text": SOURCE}).json()
            wire = base64.b64decode(staged["bytes_b64"], validate=True)
            assert json.loads(wire)["stream"] is False and hashlib.sha256(wire).hexdigest() == staged["sha256"]
            confirmation = {key: staged[key] for key in ("version", "sha256")}
            assert client.post(base + "/approve", headers=review, json=confirmation).status_code == 200
            sent = client.post(base + "/dispatch", headers=submit, json=confirmation)
            assert sent.status_code == 200 and sent.headers["X-Kavach-Verification"] == "buffered-model-confirmed"
            assert len(local.requests) == 1 and local.requests[-1]["body"] == wire
            assert sent.text.rstrip().endswith("data: [DONE]")
