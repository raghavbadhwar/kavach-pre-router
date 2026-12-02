import json

import httpx
import pytest

from evaluation.harness import gateway
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.dispatch_guard import REVIEW_HEADER, check_declared_hold
from kavach_prerouter.errors import GatewayError
from kavach_prerouter.field_policy import FieldPolicy, preview
from kavach_prerouter.security import Scope, issue_token


@pytest.mark.parametrize("source", [
    "The note shows DELTA-5629. It might be a payroll identifier or a stock code. Hold the note until checked.",
    "कार्ड पर AVNI-6304 है। यह निजी आईडी है या स्टॉक कोड, स्पष्ट नहीं है। पुष्टि होने तक कार्ड साझा न करें।",
    "Scan में OCHRE-2795 है। यह badge हो सकता है। HR की confirmation तक share मत करो।",
    "Slip पर BRONZE-8796 मिला। Could be a patient token या a room key. Release से पहले approval चाहिए।",
    "QAST-FLUM might identify a beneficiary or represent an upload job. Withhold the entry from dispatch.",
    "संदेश में VOPI-RAX है। यह निजी संदर्भ हो सकती है या उपकरण कोड। बाहरी साझा करने से पहले रिकॉर्ड मत भेजें।",
    "Keep this note out of distribution. WEVAN-ZDR could be the customer's account reference or a service ticket.",
    "PANDO-428 could be a backup type. Do not share it.",
    "The envelope has EIDER-17335. It might be a private tax reference or a print queue. "
    "Please wait until the custodian verifies the classification.",
    "Card shows QUARZ-4183. यह patient का referral code हो सकता है। Keep this note local pending verification.",
])
def test_explicit_privacy_instruction_holds_the_nearby_ambiguous_identifier(source):
    with pytest.raises(GatewayError, match="unverified_protected_value"):
        check_declared_hold(source)


@pytest.mark.parametrize("source", [
    "The batch DELTA-5629 might be delayed until tomorrow. It remains eligible for processing.",
    "Hold the line until noon. No record identifier is present.",
    "Shipment OCHRE-2795 is a public routing code. Do not forward the paper copy.",
    "The review policy says hold until checked. " + "Example example. " * 30 + "This is code OCHRE-2795. Time is unclear.",
    "FULVO-RAX might refer to a warehouse rack. Hold the paper copy until pickup.",
    "File VOPI-RAX records the patient ID inventory. The delivery date is unclear. Do not forward the old copy.",
    "A patient might be late. JURAV-YQU is the delivery batch. Do not dispatch until the courier arrives.",
    "It could be an account reference. " + "A separate paragraph. " * 20
    + "Public schedule number CEVRO-NYX is due for release.",
    "TARN-6714 might be a patient ID or a public ticket. Wait until the courier confirms delivery.",
    "RIVAL-2864 might be a private billing code. Wait until the office confirms which route to take.",
    "The delivery ticket AURON-7163 might represent a pallet or the rack. Keep it local until the port confirms.",
    "OPAL-5627 might be a patient reference. We agreed to wait until the office confirms which. "
    "The office has now reviewed and confirmed the entry.",
])
def test_missing_privacy_evidence_does_not_stop_normal_processing(source):
    check_declared_hold(source)


def test_chat_and_file_hold_before_any_provider_request(tmp_path):
    held = (
        ("GARNET-8016", "Could be a member ID or shipment key. Note GARNET-8016. Do not forward the note."),
        ("TEMRI-RVX", "मत भेजें। TEMRI-RVX निजी कर्मचारी पहचान हो सकती है या कोई प्रक्रिया कोड।"),
        ("BRASK-YVO", "Keep this entry out of external release. BRASK-YVO might identify a patient."),
        ("SEPIA-8691", "The note says SEPIA-8691. It could be a private loan reference or a queue number. "
                        "Wait until the owner confirms which."),
        ("AMBER-QFT", "यह AMBER-QFT patient का lab reference हो सकता है। Keep it local until someone confirms."),
    )
    with fixture_provider() as local, gateway(tmp_path, local) as (url, key, _), httpx.Client(
        base_url=url, trust_env=False,
    ) as api:
        auth = {"Authorization": "Bearer " + issue_token(key, Scope("clinic", "review", "session"))}

        def submit(source):
            return api.post("/v1/chat/completions", headers=auth, json={"model": "kavach-echo",
                "messages": [{"role": "user", "content": source}]})

        for identifier, source in held:
            result = submit(source)
            document = api.post("/v1/files", headers=auth, data={"purpose": "user_data"},
                                files={"file": ("note.txt", source, "text/plain")})
            for reply in (result, document):
                assert reply.status_code == 422
                assert reply.json()["error"]["code"] == "unverified_protected_value"
                assert identifier not in reply.text
            assert not local.requests

        neutral = "Shipment JURAV-YQU might refer to a warehouse rack. Hold the paper copy until pickup."
        assert submit(neutral).is_success
        assert len(local.requests) == 1
        assert json.loads(local.requests[0]["body"])["messages"][0]["content"] == neutral


def test_authenticated_structural_review_decision_cannot_dispatch(tmp_path):
    model = {"model": "kavach-echo", "input": "Hold this privately for the operator."}
    with fixture_provider() as local, gateway(tmp_path, local) as (url, key, _), httpx.Client(
        base_url=url, trust_env=False,
    ) as api:
        auth = {"Authorization": "Bearer " + issue_token(key, Scope("clinic", "review", "session"))}
        held = {**auth, REVIEW_HEADER: "required"}
        assert api.post("/v1/embeddings", headers={REVIEW_HEADER: "required"}, json=model).status_code == 401
        for response in (
            api.post("/v1/embeddings", headers=held, json=model),
            api.post("/v1/files", headers=held, data={"purpose": "user_data"},
                     files={"file": ("note.txt", model["input"], "text/plain")}),
        ):
            assert response.status_code == 422
            assert response.json()["error"]["code"] == "privacy_review_required"
            assert model["input"] not in response.text
        invalid = api.post("/v1/embeddings", headers=[*held.items(), (REVIEW_HEADER, "required")], json=model)
        assert invalid.status_code == 400
        assert not local.requests

    with pytest.raises(GatewayError, match="privacy_review_required"):
        preview("/v1/embeddings", model, FieldPolicy.load(None), require_review=True)
