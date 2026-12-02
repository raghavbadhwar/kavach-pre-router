"""Release gates over real sockets and separate service processes."""

import base64
import hashlib
import hmac
import io
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import openai
import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from pydantic import BaseModel

from evaluation.harness import CONTROL, TENDER, VALUES, gateway, require_protected, sdk
from evaluation.synthetic_provider import fixture_provider, json_bytes
from kavach_prerouter.security import Scope, Vault, issue_token

TOKENS = re.compile(rb"<KAVACH_[0-9a-f]{32}>")
A = Scope("tenant-a", "matter-8412", "shared-conversation")
B = Scope("tenant-b", "matter-8412", "shared-conversation")
PROJECTION = {"evidence": [{"id": "E1", "status": "exception", "unit": "rupees"}],
              "issueCount": 1, "omitted": 0}


@pytest.fixture
def servers(tmp_path):
    with fixture_provider() as local, fixture_provider() as external, gateway(tmp_path, local, external) as (url, key, _):
        yield url, key, local, external


def chat(api, text=TENDER, **options):
    return api.chat.completions.create(model="kavach-echo", messages=[{"role": "user", "content": text}], **options)


def headers(key, scope=A):
    return {"Authorization": "Bearer " + issue_token(key, scope)}


def capture(local):
    raw = local.requests[-1]["body"]
    require_protected(raw)
    return raw


def test_fictional_tender_round_trip(servers):
    url, key, local, external = servers
    with sdk(url, issue_token(key, A)) as api:
        reply = api.chat.completions.with_raw_response.create(
            model="kavach-echo", messages=[{"role": "user", "content": TENDER}],
        )
        assert reply.headers["cache-control"] == "no-store"
        assert reply.parse().choices[0].message.content == TENDER
    raw = capture(local)
    tokens = TOKENS.findall(raw)
    assert len(set(tokens)) == 4 and tokens[0] == tokens[-1]
    assert CONTROL.encode() in raw
    assert (len(local.requests), len(external.requests)) == (1, 0)


def test_real_restart_and_concurrent_tenant_isolation(tmp_path):
    with fixture_provider() as local:
        with gateway(tmp_path, local) as (url, key, first_pid):
            token = issue_token(key, A)
            with sdk(url, token) as api:
                assert chat(api).choices[0].message.content == TENDER
            saved = TOKENS.findall(capture(local))
        with gateway(tmp_path, local) as (url, _, next_pid):
            assert first_pid != next_pid
            with sdk(url, token) as api:
                assert chat(api).choices[0].message.content == TENDER
            assert TOKENS.findall(capture(local)) == saved

            def send(scope, marker):
                with sdk(url, issue_token(key, scope)) as api:
                    return chat(api, marker + TENDER).choices[0].message.content

            offset = len(local.requests)
            calls = [(A, "tenant-a fixture "), (B, "tenant-b fixture ")] * 2
            with ThreadPoolExecutor(max_workers=4) as pool:
                replies = list(pool.map(lambda args: send(*args), calls))
            assert replies == [marker + TENDER for _, marker in calls]
            observed = {}
            for record in local.requests[offset:]:
                require_protected(record["body"])
                text = json.loads(record["body"])["messages"][0]["content"]
                observed.setdefault(text.split(" fixture ", 1)[0], set()).add(tuple(TOKENS.findall(record["body"])))
            assert observed["tenant-a"] == {tuple(saved)}
            assert len(observed["tenant-b"]) == 1 and observed["tenant-b"] != observed["tenant-a"]
            local.forced_text = saved[0].decode()
            with sdk(url, issue_token(key, B)) as api, pytest.raises(openai.APIStatusError) as denied:
                chat(api, "attempted cross-scope fixture")
            assert denied.value.status_code in (422, 502)
            assert all(value not in str(denied.value) for value in VALUES)

    key_path = tmp_path / "signing.key"
    protected = [value.encode("utf-8") for value in VALUES] + [key_path.read_bytes().strip(),
                        (tmp_path / "storage.key").read_bytes().strip()]
    for artifact in [*tmp_path.glob("vault.db*"), tmp_path / "gateway.log"]:
        assert all(value not in artifact.read_bytes() for value in protected)


def test_same_tenant_and_conversation_are_partitioned_by_signed_application(servers):
    url, key, local, _ = servers
    owner = Scope(A.tenant, A.matter, A.session, application="claims")
    outsider = Scope(A.tenant, A.matter, A.session, application="payroll")
    with sdk(url, issue_token(key, owner)) as api:
        assert chat(api).choices[0].message.content == TENDER
    local.forced_text = TOKENS.findall(capture(local))[0].decode()
    with sdk(url, issue_token(key, outsider)) as api, pytest.raises(openai.APIStatusError) as denied:
        chat(api, "cross-application fixture")
    assert denied.value.status_code in (422, 502)


def test_expiry_denies_previous_mapping(tmp_path):
    with fixture_provider() as local, gateway(tmp_path, local, ttl=3) as (url, key, _):
        with sdk(url, issue_token(key, A)) as api:
            assert chat(api).choices[0].message.content == TENDER
            local.forced_text = TOKENS.findall(capture(local))[0].decode()
            time.sleep(3.1)
            with pytest.raises(openai.APIStatusError) as denied:
                chat(api, "neutral fixture")
            assert denied.value.status_code in (422, 502)


def invalid_policy(key):
    def b64(value):
        return base64.urlsafe_b64encode(value).decode().rstrip("=")

    segments = issue_token(key, A).split(".")
    payload = json.loads(base64.urlsafe_b64decode(segments[1] + "==="))
    payload["policy"] = "UNKNOWN"
    prefix = segments[0] + "." + b64(json_bytes(payload))
    signature = b64(hmac.digest(key, prefix.encode(), hashlib.sha256))
    return "Bearer " + prefix + "." + signature


def test_routing_denials_and_closed_external_projection(servers):
    url, key, local, external = servers
    data = {"model": "kavach-echo", "messages": [{"role": "user", "content": TENDER}]}
    advice = {"backend": "synthetic-external", **PROJECTION}
    with httpx.Client(base_url=url, trust_env=False) as api:
        assert api.post("/v1/chat/completions", headers=headers(key), json=data).status_code == 200
        assert (len(local.requests), len(external.requests)) == (1, 0)

        local.unavailable = True
        for _ in range(2):
            assert api.post("/v1/chat/completions", headers=headers(key), json=data).status_code in (502, 503)
        assert (len(local.requests), len(external.requests)) == (3, 0)

        assert api.post("/v1/chat/completions", headers={"Authorization": invalid_policy(key)}, json=data).status_code == 401
        assert (len(local.requests), len(external.requests)) == (3, 0)

        local.unavailable = False
        local.redirect = external.url + "/v1/chat/completions"
        assert api.post("/v1/chat/completions", headers=headers(key), json=data).status_code in (502, 503)
        assert (len(local.requests), len(external.requests)) == (4, 0)

        def request(scope, data=advice):
            return api.post("/internal/v1/advice", headers=headers(key, scope), json=data)

        assert request(Scope("a", "b", "c", adviser=True, synthetic=True)).status_code == 403
        assert request(Scope("a", "b", "c", "CLOUD_ALLOWED", adviser=True)).status_code == 403
        allowed = Scope("a", "b", "c", "CLOUD_ALLOWED", adviser=True, synthetic=True)
        assert request(allowed, {**advice, "preview": TENDER}).status_code == 400
        assert len(external.requests) == 0
        reply = request(allowed)
        assert reply.status_code == 200 and reply.json()["state"] == "accepted"
        assert len(external.requests) == 1
        projected = capture(external)
        assert json.loads(projected)["state"] == PROJECTION
        assert TENDER.encode() not in projected


@pytest.mark.parametrize(("probabilities", "state"), [
    ((0.749, 0.25, 0.001), "abstained"),
    ((0.75, 0.24, 0.01), "accepted"),
    ((0.9, 0.3, 0.01), "abstained"),
])
def test_local_decider_probability_gate(servers, probabilities, state):
    url, key, local, external = servers
    local.probabilities = probabilities
    with httpx.Client(base_url=url, trust_env=False) as api:
        reply = api.post("/internal/v1/advice", headers=headers(key, Scope("a", "b", "c", adviser=True)),
                         json={"backend": "local-decider", **PROJECTION})
    assert reply.status_code == 200 and reply.json()["state"] == state
    assert (len(local.requests), len(external.requests)) == (1, 0)
    assert json.loads(capture(local))["state"] == PROJECTION


def test_structured_adviser_rejects_invented_citations(servers):
    url, key, local, external = servers
    local.structured_opinion = {"recommendation": "PROCEED", "evidenceIds": ["E99"]}
    with httpx.Client(base_url=url, trust_env=False) as api:
        reply = api.post("/internal/v1/advice", headers=headers(key, Scope("a", "b", "c", adviser=True)),
                         json={"backend": "local-structured", **PROJECTION})
    assert reply.status_code == 200 and reply.json()["state"] == "abstained"
    assert (len(local.requests), len(external.requests)) == (1, 0)


def test_models_embeddings_and_responses(servers):
    url, key, local, _ = servers
    with sdk(url, issue_token(key, A)) as api:
        models = api.models.list()
        assert [model.id for model in models.data] == ["kavach-echo"]
        embedding = api.embeddings.create(model="kavach-echo", input=[TENDER, CONTROL])
        assert [item.embedding for item in embedding.data] == [[0.125, -0.25, 0.5]] * 2
        assert api.responses.create(model="kavach-echo", input=TENDER).output_text == TENDER
    assert [record["path"] for record in local.requests] == ["/v1/models", "/v1/embeddings", "/v1/responses"]
    for record in local.requests:
        require_protected(record["body"])


def test_streamed_chat_and_tool_arguments(servers):
    url, key, local, _ = servers
    with sdk(url, issue_token(key, A)) as api:
        stream = chat(api, stream=True)
        assert "".join(chunk.choices[0].delta.content or "" for chunk in stream if chunk.choices) == TENDER
        with_tools = chat(api, stream=True, tools=[{"type": "function", "function": {
            "name": "inspect_tender", "description": "Contact " + VALUES[-1],
            "parameters": {"type": "object", "properties": {"value": {"type": "string"}}},
        }}])
        pieces = []
        for chunk in with_tools:
            if chunk.choices:
                for tool in chunk.choices[0].delta.tool_calls or []:
                    if tool.function and tool.function.arguments:
                        pieces.append(tool.function.arguments)
        assert json.loads("".join(pieces)) == {"value": TENDER}
    for record in local.requests:
        require_protected(record["body"])


def test_streamed_responses(servers):
    url, key, local, _ = servers
    with sdk(url, issue_token(key, A)) as api:
        with api.responses.create(model="kavach-echo", input=TENDER, stream=True) as stream:
            events = list(stream)
    assert "".join(event.delta for event in events if event.type == "response.output_text.delta") == TENDER
    assert events[-1].response.output_text == TENDER
    capture(local)
    with sdk(url, issue_token(key, A)) as api:
        with api.responses.stream(model="kavach-echo", input=TENDER) as stream:
            assert stream.get_final_response().output_text == TENDER
    capture(local)


def test_sdk_chat_stream_with_multiple_strict_tools(servers):
    class Note(BaseModel):
        value: str

    class Verify(BaseModel):
        value: str

    url, key, local, _ = servers
    with sdk(url, issue_token(key, A)) as api:
        with api.chat.completions.stream(
            model="kavach-echo", messages=[{"role": "user", "content": TENDER}],
            tools=[openai.pydantic_function_tool(Note), openai.pydantic_function_tool(Verify)],
        ) as stream:
            final = stream.get_final_completion()
    assert [call.function.parsed_arguments.value for call in final.choices[0].message.tool_calls] == [TENDER, TENDER]
    capture(local)


def test_streamed_responses_tools_and_structured_tool_output(servers):
    url, key, local, _ = servers
    tool = {"type": "function", "name": "inspect_tender", "description": "Contact " + VALUES[-1],
            "parameters": {"type": "object", "properties": {"value": {"type": "string"}}}, "strict": False}
    with sdk(url, issue_token(key, A)) as api:
        with api.responses.create(model="kavach-echo", input=TENDER, tools=[tool], stream=True) as stream:
            events = list(stream)
        assert json.loads("".join(event.delta for event in events
                                  if event.type == "response.function_call_arguments.delta")) == {"value": TENDER}
        assert json.loads(events[-1].response.output[0].arguments) == {"value": TENDER}
        result = api.responses.create(model="kavach-echo", input=[
            {"type": "function_call", "call_id": "call_fixture", "name": "inspect_tender",
             "arguments": json.dumps({"nested": [{"contact": VALUES[-1]}]})},
            {"type": "function_call_output", "call_id": "call_fixture",
             "output": json.dumps({"result": VALUES[1]})},
        ])
        arguments, output = result.output_text.splitlines()
        assert json.loads(arguments) == {"nested": [{"contact": VALUES[-1]}]}
        assert json.loads(output) == {"result": VALUES[1]}
    for record in local.requests:
        require_protected(record["body"])


def pdf_fixture(text):
    writer = PdfWriter()
    page = writer.add_blank_page(300, 300)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                             NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})
    })
    content = DecodedStreamObject()
    content.set_data(f"BT /F1 10 Tf 12 240 Td ({text}) Tj ET".encode("ascii"))
    page[NameObject("/Contents")] = writer._add_object(content)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


@pytest.mark.parametrize("suffix", ["txt", "md", "csv", "pdf"])
def test_file_lifecycle_and_provider_bytes(servers, suffix):
    url, key, local, external = servers
    text = f"Record {VALUES[1]} email {VALUES[-1]}"
    content = pdf_fixture(text) if suffix == "pdf" else text.encode()
    filename = f"fixture-{VALUES[1]}.{suffix}"
    with sdk(url, issue_token(key, A)) as api:
        uploaded = api.files.create(file=(filename, content), purpose="user_data")
        assert uploaded.filename == filename and uploaded.bytes == len(content)
        raw_upload = capture(local)
        assert b"filename=" in raw_upload and filename.encode() not in raw_upload and content not in raw_upload
        assert api.files.retrieve(uploaded.id).filename == filename
        assert api.files.content(uploaded.id).read() == content
        if suffix == "pdf":
            output = api.responses.create(model="kavach-echo", input=[
                {"role": "user", "content": [{"type": "input_file", "file_id": uploaded.id}]},
            ])
            assert output.output_text.strip() == text
        else:
            output = api.chat.completions.create(model="kavach-echo", messages=[
                {"role": "user", "content": [{"type": "file", "file": {"file_id": uploaded.id}}]},
            ])
            assert output.choices[0].message.content.strip() == text
        capture(local)
    with sdk(url, issue_token(key, B)) as outsider, pytest.raises(openai.NotFoundError):
        outsider.files.content(uploaded.id)
    assert (len(local.requests), len(external.requests)) == (2, 0)


def test_scoped_file_handle_can_contain_a_card_shaped_suffix(servers, tmp_path):
    url, key, local, external = servers
    handle = "file_5d34ea01b06029e2e4b8067137411634"
    upstream = "file-provider-fixture"
    source = "Fictional reference content."
    local.files[upstream] = source.encode()
    storage_key = bytes.fromhex((tmp_path / "storage.key").read_text().strip())
    vault = Vault(tmp_path / "vault.db", storage_key)
    vault.put_file(A, {"upstream_id": upstream}, identifier=handle)
    messages = [{"role": "user", "content": [{"type": "file", "file": {"file_id": handle}}]}]

    with sdk(url, issue_token(key, B)) as outsider, pytest.raises(openai.NotFoundError):
        outsider.chat.completions.create(model="kavach-echo", messages=messages)
    assert not local.requests
    with sdk(url, issue_token(key, A)) as owner:
        reply = owner.chat.completions.create(model="kavach-echo", messages=messages)
    assert reply.choices[0].message.content == source
    raw = capture(local)
    assert upstream.encode() in raw and handle.encode() not in raw
    assert not external.requests


def test_unsupported_request_never_dispatches(servers):
    url, key, local, external = servers
    with httpx.Client(base_url=url, trust_env=False) as api:
        result = api.post("/v1/chat/completions", headers=headers(key), json={
            "messages": [{"role": "user", "content": TENDER}], "model": "kavach-echo", "unknown": TENDER,
        })
        assert result.status_code == 400 and all(value not in result.text for value in VALUES)
    assert not local.requests and not external.requests


def test_raw_tool_number_is_checked_before_normalization(servers):
    url, key, local, _ = servers
    aadhaar = VALUES[0].replace(" ", "")
    with httpx.Client(base_url=url, trust_env=False) as api:
        result = api.post("/v1/responses", headers=headers(key), json={
            "model": "kavach-echo",
            "input": [{"type": "function_call", "call_id": "call_fixture", "name": "inspect_tender",
                       "arguments": f'{{"number":{aadhaar}.1e-350}}'}],
        })
    assert result.status_code == 400
    assert not local.requests


def test_industry_keys_protect_repeated_values_in_tool_payloads(servers):
    url, key, local, external = servers
    identifier = "PAYK-74ER-W16X"
    args = {"more": {"employee_id": identifier, "repeated": identifier}}
    messages = [
        {"role": "user", "content": f"Compare {identifier}."},
        {"role": "assistant", "content": None, "tool_calls": [{
            "id": "call_x", "type": "function",
            "function": {"name": "inspect", "arguments": json.dumps(args)},
        }]},
    ]
    with httpx.Client(base_url=url, trust_env=False) as api:
        post = lambda: api.post("/v1/chat/completions", headers=headers(key),
                                json={"model": "kavach-echo", "messages": messages})
        assert post().status_code == 200
        body = capture(local)
        assert identifier.encode() not in body and len(set(TOKENS.findall(body))) == 1
        args["more"]["employee_id"] = 12345
        messages[-1]["tool_calls"][0]["function"]["arguments"] = json.dumps(args)
        assert post().status_code == 422
    assert len(local.requests) == 1 and not external.requests


def test_industry_csv_keeps_original_for_the_owner_and_withholds_protected_columns(servers):
    url, key, local, external = servers
    identifier = b"LABK-74FW-M38Y"
    original = b"lab_record_code,summary\n" + identifier + b",specimen received\n"
    with sdk(url, issue_token(key, A)) as api:
        uploaded = api.files.create(file=("intake.csv", original, "text/csv"), purpose="user_data")
        assert api.files.content(uploaded.id).read() == original
    assert identifier not in capture(local) and b"specimen received" in capture(local)
    assert len(local.requests) == 1 and not external.requests
