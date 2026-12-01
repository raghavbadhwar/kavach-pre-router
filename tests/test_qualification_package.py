import json

import httpx

from evaluation.qualification.model import MODEL_NAME, record_model
from evaluation.synthetic_provider import fixture_provider


def test_recorded_model_relays_exact_provider_bytes():
    body = b'{"model":"kavach-qualification-local", "messages":[{"role":"user","content":"fictional"}]}'
    with fixture_provider() as fixture, record_model(fixture.url) as provider:
        with httpx.Client(trust_env=False) as client:
            response = client.post(provider.url + "/v1/chat/completions", content=body)
    assert response.status_code == 200
    assert fixture.requests[0]["body"] == provider.requests[0]["body"] == body
    assert provider.requests[0]["response"] == response.content
    assert json.loads(response.content)["model"] == MODEL_NAME
