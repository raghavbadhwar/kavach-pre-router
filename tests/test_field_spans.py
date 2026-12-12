"""Synthetic English field shapes, cross-format boundaries and local replies."""

from types import SimpleNamespace

import pytest

from kavach_prerouter.codex_privacy import check_reply, mask_prompt
from kavach_prerouter.errors import GatewayError
from kavach_prerouter.field_spans import spans
from tests.test_context_privacy import FakeVault


@pytest.mark.parametrize("text,values", [
    ("**Home Address:** 7 Sky Ave, Mockville, OR 00001; public: ready", ["7 Sky Ave, Mockville, OR 00001"]),
    ("**Password**: fictionalDemo! Check status.", ["fictionalDemo!"]),
    ("**Password**: fictionalDemo?. Check status.", ["fictionalDemo?."]),
    ('Field,Value\nHome address,"2 Tree Ln,\nBirch Town"\nNote,Open', ["2 Tree Ln,\nBirch Town"]),
    ('Internal id,RC-824\nStatus,Open', ["RC-824"]),
    ("**VIN**: KVB00000Q36M00011. Check data.", ["KVB00000Q36M00011"]),
    ("Employee ID: XYZ-22 must be reported.", ["XYZ-22"]),
    ("Full Name: Anna R. Bell. Keep this line.", ["Anna R. Bell"]),
    ("Private alias: Maroon Elm. Later.", ["Maroon Elm"]),
    ("Confidential codename: Amber Field, Status: active", ["Amber Field"]),
    ("__Internal ID__ = B-902; Status: active", ["B-902"]),
    ('{"homeAddress":"Sky Drive","personal_name":"Jane Lake","notes":"Open"}', ["Sky Drive", "Jane Lake"]),
    (r'{"home\u0041ddress":"Willow Road","status":"Ready"}', ["Willow Road"]),
    (r'{"privateAlias":"Star \"East\"","remaining":5}', [r'Star \"East\"']),
    ("| **Private alias** | Blue Jay |", ["Blue Jay"]),
    ("| Name | Status |\n|:---|---:|\n| Alice Doyle | open |", ["Alice Doyle"]),
    ("|Status|Internal ID|Full name|\n|---|---|---|\n||T-310|John Cane|", ["T-310", "John Cane"]),
    ('field,value\r\nhome address,"3 Finch Ave, Willow"\r\nstatus,Done', ["3 Finch Ave, Willow"]),
    ("Field\tValue\nPassword\tSynthetic No. 3\nStatus\tFinished", ["Synthetic No. 3"]),
    ("Internal ID\tINT-81\nPrivate alias\tNight Birch", ["INT-81", "Night Birch"]),
    ("Name,Status\nTomas Olive,Open\nVera Yard,Done", ["Tomas Olive", "Vera Yard"]),
    ('status,private_alias,postalAddress\nReady,"Rain, King","21 Bridge St, Lake"', ["Rain, King", "21 Bridge St, Lake"]),
    ("status\tfull_name\tinternal_id\n\tNadia Bell\tS-9000", ["Nadia Bell", "S-9000"]),
    ("File name: invoice.docx. Public ID: 880.", []),
    ("Required columns include home address, internal ID and private alias.", []),
])
def test_labeled_offsets(text, values):
    assert [text[a:b] for a, b in spans(text)] == values


@pytest.mark.parametrize("text,secret", [
    ('{"private_alias":"wild orchard","status":"Completed"}', "wild orchard"),
    ("**Password**: fictionalDemo! Status: Completed", "fictionalDemo!"),
    ("Internal ID: K-491; Status: Completed", "K-491"),
    ("| **Home Address** | 33 River Drive |\nStatus: Completed", "33 River Drive"),
    ('Field,Value\nPostal address,"8 Field Road, Oak"\nStatus,Completed', "8 Field Road, Oak"),
])
def test_controlled_field_round_trip(text, secret):
    vault = FakeVault()
    scope = SimpleNamespace(capabilities={"reveal"})
    masked = mask_prompt(scope, "test", text, [], vault)
    assert secret not in masked and "Completed" in masked
    assert check_reply(scope, "test", masked, masked, vault)["answer"] == text
    output = check_reply(scope, "test", masked, text, vault)["answer"]
    assert secret not in output and "Completed" in output


def test_oversize_label_holds_without_partial_match():
    with pytest.raises(GatewayError, match="unverified_protected_value"):
        list(spans("Private alias: " + "a" * 513))
