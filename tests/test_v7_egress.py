"""Review boundary regression on fictional credentials, aliases and useful counts."""

import json

import pytest

from kavach_prerouter.egress_guard import check_egress
from kavach_prerouter.errors import GatewayError

TOKEN = "<KAVACH_a0b1c2d3e4f56789a0b1c2d3e4f56789>"
ALIAS = "[PRIVATE_3_ac22f108]"


def wire(content):
    return json.dumps({"messages": [{"role": "user", "content": content}]}).encode()


@pytest.mark.parametrize("content", [
    "The password on my tablet is sprig!stone.",
    "Relay: violet_cloud is the new service password.",
    "The billing card ending in 394 needs attention.",
    "Use code 159 on your card.",
    "Enter ３１４ to authenticate.",
    "092 is your temporary CVV.",
    "The code for your new card is 573.",
    "The service requires a 9516 code to connect.",
    "218 is required to verify the payment.",
    "Use 8163 as your PIN.",
    "Backup code for your web portal is 334 801.",
    "cardCVV: 218", "Access code 4501", "CCV: 613", "Passcode for this account is 4736.",
    "The card verification value was 245.",
    "78 85 is your PIN.",
    "CVC | 748", "**CVV**: 416",
    "HTTP cookie value was `theme=fictional`.",
    "Use spring-weather as the password for the temporary portal.",
    "Password of tiny_synthetic.",
    "Passphrase — “violet velvet”.",
    "Set-Cookie: sid=made-up; HttpOnly",
    "session_id = synthetic",
    "The session contains eyJfictional123.c2FtcGxl.invalidsignature.",
    {"sessionCookie": "synthetic"},
    json.dumps({"csrf_token": "synthetic"}),
    {"creditCardCVV": 615}, {"verificationCode": "2345"},
    {"one_time_password": "synthetic"},
])
def test_guard_holds_residual_credentials(content):
    with pytest.raises(GatewayError, match="egress_privacy_hold") as exc:
        check_egress(wire(content))
    assert exc.value.status == 422


@pytest.mark.parametrize("marker", [TOKEN, ALIAS])
@pytest.mark.parametrize("template", [
    "Access code | {}$",
    "password: {}suffix",
    "API key: {}_tail",
    "Bearer {}tail",
    "Authorization: Bearer {}.fragment",
    "Cookie: {}=still-visible",
    "Set-Cookie: {}; sid=still-visible",
    "Cookie: {}; profile=still-visible",
    "Confirm {} and 953.",
    "The card {} ending with 831.",
    "Enter {} along with 501.",
])
def test_guard_holds_incomplete_masks(marker, template):
    with pytest.raises(GatewayError, match="egress_privacy_hold"):
        check_egress(wire(template.format(marker)))


@pytest.mark.parametrize("content", [
    "Use 200 for the HTTP status code. ZIP code 45678.",
    "Enter 324 boxes into inventory. 2024 fiscal year ending in 2025.",
    "For error code 403, check your password policy and try again.",
    "Please rotate your password. Use a strong unique password.",
    "Confirm the order of 130 bolts and 920 nuts.",
    f"Card number: {TOKEN}. Pay 534 dollars.",
    f"Confirm {ALIAS} and 587 packages.",
    f"Authorization: Bearer {TOKEN} expires in 150 days.",
    'Explain the "API key" of type string.',
    "**Authorization**\n\n- Employee handbook",
    f"Set-Cookie: {TOKEN}; Path=/; HttpOnly",
    f"Cookie: {ALIAS}",
    f"Use {TOKEN} as the password for the kiosk.",
    f"Passphrase: “{TOKEN}”",
    f"Password: `{ALIAS}`.",
    {"csrf_token": TOKEN, "securityCode": ALIAS},
])
def test_guard_preserves_safe_controls(content):
    check_egress(wire(content))


def chat():
    from kavach_prerouter.codex_privacy import PROMPT_INSTRUCTIONS

    return {"model": "demo", "messages": [
        {"role": "system", "content": PROMPT_INSTRUCTIONS},
        {"role": "user", "content": TOKEN},
    ]}


def test_fixed_instructions_role_and_top_level_key_are_not_source_words():
    check_egress(json.dumps(chat()).encode(), ("older", "source", "user", "age"))


@pytest.mark.parametrize("kind,term", [
    ("role", "user"), ("key", "age"), ("source", "source"), ("nested", "age"),
    ("model", "source"), ("system", "source"), ("extra", "source"), ("repeated", "source"),
])
def test_only_exact_gateway_protocol_literals_are_excluded(kind, term):
    body = chat()
    messages = body["messages"]
    if kind == "role":
        messages[1]["role"] = "user-secret"
    elif kind == "key":
        messages[1]["messages"] = "extra"
    elif kind == "source":
        messages[1]["content"] = "a hidden source"
    elif kind == "nested":
        messages[1]["content"] = json.dumps(chat())
    elif kind == "model":
        body["model"] = "source"
    elif kind == "system":
        messages[0]["content"] += " extra"
    elif kind == "extra":
        messages[0]["metadata"] = "source"
    else:
        messages.append(messages[0].copy())
    with pytest.raises(GatewayError, match="egress_privacy_hold"):
        check_egress(json.dumps(body).encode(), (term,))

@pytest.mark.parametrize("marker", [ALIAS, TOKEN])
def test_redacted_device_password_is_allowed(marker):
    check_egress(wire(f"The password on the device is {marker}. Replace it."))
    check_egress(wire(f"{marker} is our temporary password."))
    check_egress(wire("What is the device password policy?"))


@pytest.mark.parametrize("text", [
    f"Verify 206 for card {TOKEN}.",
    f"Code on card {ALIAS} was 063.",
    f"Use {ALIAS} and confirm the correct 461.",
    "Billing is currently routed through 054.",
    "Paid via 291 credits; verify with the bank issuer.",
])
def test_egress_holds_unmasked_payment_codes(text):
    with pytest.raises(GatewayError, match="egress_privacy_hold"):
        check_egress(wire(text))


@pytest.mark.parametrize("text", [
    f"Verify {ALIAS} for card {TOKEN}.",
    f"Use {ALIAS} and confirm the correct 431 units.",
    "Billing is valid through 2029.",
    f"Prepare the report for 2026 for {TOKEN}.",
    "Payment is made via 450 credits.",
    "Payments using 421.50 are processed tomorrow.",
])
def test_egress_preserves_payment_utility(text):
    check_egress(wire(text))
