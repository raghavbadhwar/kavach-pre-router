"""Synthetic contact and credential boundaries in complete local round trips."""

from types import SimpleNamespace

import pytest

from kavach_prerouter.codex_privacy import check_reply, mask_prompt
from kavach_prerouter.credential_spans import spans
from kavach_prerouter.errors import GatewayError
from tests.test_context_privacy import FakeVault


@pytest.mark.parametrize("template,value", [
    ("<apiKey>{}</apiKey>", "mock-short-key"),
    ("<accountNumber>{}</accountNumber>", "demo-number"),
    ("<employeeId>{}</employeeId>", "fictional"),
    ("Reference {}", "12345678-1245-4123-abcd-a1b2c3d4e5f6"),
    ("API keys, such as {}", "dummy_Mixed_42"),
    ("**user name** \"{}\"", "demo_42"),
    ("**SWIFT BIC:** {}", "MOCKZZ11LAB"),
    ("BIC code, {}", "mockzz11"),
    ("Your CVV code is {}", "043"),
    ("Customer ID being {}", "ZZ-0007"),
    ("Policy number: {}", "HX-88882"),
    ("Vehicle identification number (VIN): {}", "XYZ1234"),
    ("HTTP cookie named {}", "sid=test123; Secure"),
    ("**Postcode:** {}", "02139"),
    ("Send to postcode {}", "AA1 1AA"),
    ("Blood type, {}", "AB negative"),
    ("GPS {}", "12.345 -67.890"),
    ("Map point {}", "(37.1234, -120.8765)"),
    ("Emergency location {}", "Latitude: 47.321, Longitude: -122.444"),
    ("Source {}", "sftp://example.invalid/billing/dummy"),
])
def test_private_scalar_roundtrip(template, value):
    scope = SimpleNamespace(capabilities={"reveal"})
    vault = FakeVault()
    source = template.format(value) + "\nKeep 18 boxes"
    masked = mask_prompt(scope, "r", source, [], vault)
    assert value not in masked and "Keep 18 boxes" in masked
    assert check_reply(scope, "r", masked, masked, vault)["answer"] == source
    assert value not in check_reply(scope, "r", masked, source, vault)["answer"]


def test_xml_bounds_and_unrelated_content():
    assert not list(spans("<accounting>4 invoices</accounting><passwordPolicy>12 characters</passwordPolicy>"))
    assert not list(spans("<apiKey>  </apiKey><items>50</items>"))
    with pytest.raises(GatewayError, match="unverified_protected_value"):
        list(spans("<password>" + "X" * 513 + "</password>"))
