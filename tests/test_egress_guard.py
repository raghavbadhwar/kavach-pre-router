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
    with pytest.raises(GatewayError):
        check_egress(wire({"reference": 12345}), ("12345",))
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


@pytest.mark.parametrize("value", [
    "Call (02) 5550 0123", "080.5550.0125", "08055500125",
    "Call +44 (0)20 7946 0123", "Mobile 07700 900123", "0044 20 7946 0123",
    "Call me at 5550123", "Phone: 555-0123", "(202)555-0123", "202.555.0123x42", "2025550123",
    "+33\u202f1\u202f99\u202f00\u202f00\u202f01", "000 12 3456", "000.12.3456",
    "000\u201112\u20113456", "000123456", "SSN 000-00-0000",
    "IBAN: XX00 0000 0000 0000", "Verification code is 9876", "OTP: 012345", "Auth token was fiction123", "passcode: 42",
    "Bank account no. 98765432", "CVV2=123", "Routing number #000000001",
    {"phoneNumber": 5550123}, {"one": {"access_token": "abc"}},
    {"account_number": "EE-12345"}, {"cvv": "012"}, {"data": [2025550123]},
    json.dumps({"social_security_number": "000 00 0000"}),
    json.dumps({"arguments": json.dumps({"passcode": "abc"})}),
])
def test_independent_wire_guard_rejects_residual_values(value):
    with pytest.raises(GatewayError, match="egress_privacy_hold"):
        check_egress(wire(value))


@pytest.mark.parametrize("value", [
    {"Authorization": "Bearer <KAVACH_0123456789abcdef0123456789abcdef>"},
    "Batch 1234 5678 9012, revision 3.4.5, quantity 4567",
    "Report on 2026-01-01 at 09:15 for $1,250.50.",
    "Shipment SKU123456789Z. Temperature +123.45",
    "Call [PHONE_1_a1b2c3d4] or check the account balance.",
    "PIN: <KAVACH_0123456789abcdef0123456789abcdef> on file",
    {"access_token": "[PRIVATE_1_a1b2c3d4]", "accountNumber": "[PRIVATE_2_b1c2d3e4]"},
    json.dumps({"phone_number": "<KAVACH_0123456789abcdef0123456789abcdef>"}),
])
def test_wire_guard_allows_masked_and_public_values(value):
    check_egress(wire(value))
