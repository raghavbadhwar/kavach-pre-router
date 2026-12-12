"""The final cloud guard operates independently of local masking."""
import json

import pytest

from kavach_prerouter.egress_guard import check_egress
from kavach_prerouter.errors import GatewayError
from tests.test_assist_cloud import MODEL, SUBMIT, connected, prepare

TOKEN = "<KAVACH_0123456789abcdef0123456789abcdef>"
ALIAS = "[ID_2_a1b2c3d4]"


@pytest.mark.parametrize("value", [
    "The patient's medical record number is HS/08/44.",
    "Passport no. XJ-4037", "MRN F8-11", "Health plan beneficiary number | 5KL9-HF7",
    "**Device ID**: QP/34A", "Customer ID: XZ-７9", "employeeID = G-271",
    "A service token: fictionalOnly", "Bearer demo54_testing", "API key abcZ56test",
    "-----BEGIN PRIVATE KEY-----", "-----BEGIN EC PRIVATE KEY-----",
    f"Reference 12-{TOKEN}", f"{TOKEN}/43", f"Status {ALIAS}8", f"9{ALIAS}",
    {"patientId": 482}, {"account": {"private_key": "fake"}},
    json.dumps({"arguments": json.dumps({"session_token": "demo"})}),
])
def test_uncertain_values_hold(value):
    with pytest.raises(GatewayError, match="egress_privacy_hold") as blocked:
        check_egress(json.dumps({"content": value}).encode())
    assert blocked.value.status == 422


@pytest.mark.parametrize("value", [
    "Explain the employee ID format in 3 lines.", "Update 4 device identifiers.",
    "Rotate the API key before 2027.", "Vendor SKU XJ-4037. 32 boxes received.",
    f"Medical record number: {TOKEN}. Recheck in 12 days.",
    f"Bearer {ALIAS} expires in 90 seconds.",
    {"patientID": TOKEN, "device_id": ALIAS},
])
def test_public_and_fully_masked_controls(value):
    check_egress(json.dumps({"content": value}).encode())


def test_review_refuses_missed_secret_before_approval_then_accepts_correction(tmp_path, monkeypatch):
    # Exercise the review service under an injected local detector miss.
    with connected(tmp_path, monkeypatch, reviewed=True) as (api, auth, calls, _, _):
        owner = auth()
        reviewer = auth(actor="second", reviewer=True)
        source = "Audit the service token: fictitiousOnly"
        payload = {"model": MODEL, "prompt": source}
        with monkeypatch.context() as patch:
            patch.setattr("kavach_prerouter.assist.mask_prompt", lambda *args, **kwargs: source)
            held = api.post(SUBMIT, headers=owner, json=payload)
        assert held.status_code == 202
        path = "/internal/v1/reviews/" + held.json()["review_id"]
        response = api.post(path + "/prepare", headers=reviewer, json={"version": 1})
        assert response.status_code == 422 and "fictitiousOnly" not in response.text
        assert response.json()["error"]["code"] == "egress_privacy_hold"
        assert not calls
        corrected = api.post(SUBMIT, headers=owner, json=payload | {"sensitive_values": ["fictitiousOnly"]})
        _, _, wire = prepare(api, reviewer, corrected)
        assert b"fictitiousOnly" not in wire and not calls
