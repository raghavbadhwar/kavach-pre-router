import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from kavach_prerouter import connected_provider
from kavach_prerouter.egress_guard import check_egress
from kavach_prerouter.errors import GatewayError


def wire(value):
    return json.dumps({"messages": [{"role": "user", "content": value}]}).encode()


@pytest.mark.parametrize("value", [
    "Reach me at synthetic.person@example.test",
    "Call (202) 555-0134",
    "SSN 123-45-6789",
    "PIN - 8706",
    "CVV is 829",
    "Account number: 93218476",
    "card 4111 1111 1111 1111",
    "api key: sk-proj-abcdefghijklmnopqrstuvwxyz",
    "Authorization: Bearer fictional-token",
    "Authorization: Basic fictional-token",
    "Secret: sk-or-v1-abcdefghijklmnopqrstuvwxyz",
    "<KAVACH_broken>",
    "<ＫＡＶＡＣＨ_123>",
    "synthetic\u200b.person@example.test",
    json.dumps({"password": "faux-secret-123"}),
    json.dumps({"value": "synthetic.person@example.test"}),
    r'{"value": "synthetic\u002eperson@example.test"}',
])
def test_rejects_sensitive_or_malformed_content(value):
    with pytest.raises(GatewayError, match="egress_privacy_hold"):
        check_egress(wire(value))


def test_private_terms_and_safe_masked_values():
    check_egress(wire("Authorization: Bearer <KAVACH_0123456789abcdef0123456789abcdef> expired"))
    check_egress(wire("password: [PRIVATE_1_a1b2c3d4] expired"))
    check_egress(wire("Project <KAVACH_0123456789abcdef0123456789abcdef> [EMAIL_1_a1b2c3d4] ticket ABC-123"), ("Nightingale",))
    check_egress(wire(json.dumps({"password": "[SECRET_1_a1b2c3d4]"})))
    with pytest.raises(GatewayError):
        check_egress(wire("NIGHT\u200bINGALE"), ("Nightingale",))


def test_provider_blocks_before_dispatch(monkeypatch):
    requests = []
    async def exercise():
        provider = connected_provider.ConnectedProvider("synthetic-key", "fixture", "vendor/model")
        await provider._client.aclose()
        provider._client = httpx.AsyncClient(transport=httpx.MockTransport(
            lambda request: requests.append(request) or httpx.Response(200, json={})))
        monkeypatch.setattr(connected_provider, "assert_active", lambda _: None)
        scope = SimpleNamespace(qualified=True, capabilities={"submit"}, policy="CLOUD_ALLOWED")
        with pytest.raises(GatewayError, match="egress_privacy_hold"):
            await provider.chat(scope, {"model": "vendor/model", "messages": [
                {"role": "user", "content": "Nightingale"}]}, lambda: None, private_terms=("Nightingale",))
        await provider.aclose()
    asyncio.run(exercise())
    assert not requests
