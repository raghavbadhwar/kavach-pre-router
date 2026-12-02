import httpx
import pytest

from evaluation.harness import gateway
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.dispatch_guard import check_declared_hold
from kavach_prerouter.errors import GatewayError
from kavach_prerouter.security import Scope, issue_token


@pytest.mark.parametrize("source", [
    "The note shows DELTA-5629. It might be a payroll identifier or a stock code. Hold the note until checked.",
    "कार्ड पर AVNI-6304 है। यह निजी आईडी है या स्टॉक कोड, स्पष्ट नहीं है। पुष्टि होने तक कार्ड साझा न करें।",
    "Scan में OCHRE-2795 है। यह badge हो सकता है। HR की confirmation तक share मत करो।",
    "Slip पर BRONZE-8796 मिला। Could be a patient token या a room key. Release से पहले approval चाहिए।",
])
def test_explicit_privacy_instruction_holds_the_nearby_ambiguous_identifier(source):
    with pytest.raises(GatewayError, match="unverified_protected_value"):
        check_declared_hold(source)


@pytest.mark.parametrize("source", [
    "The batch DELTA-5629 might be delayed until tomorrow. It remains eligible for processing.",
    "Hold the line until noon. No record identifier is present.",
    "Shipment OCHRE-2795 is a public routing code. Do not forward the paper copy.",
    "The review policy says hold until checked. " + "Example example. " * 30 + "This is code OCHRE-2795. Time is unclear.",
])
def test_missing_privacy_evidence_does_not_stop_normal_processing(source):
    check_declared_hold(source)


def test_chat_and_file_hold_before_any_provider_request(tmp_path):
    source = "Could be a member ID or shipment key. Note GARNET-8016. Do not forward the note."
    with fixture_provider() as local, gateway(tmp_path, local) as (url, key, _), httpx.Client(
        base_url=url, trust_env=False,
    ) as api:
        auth = {"Authorization": "Bearer " + issue_token(key, Scope("clinic", "review", "session"))}
        result = api.post("/v1/chat/completions", headers=auth, json={"model": "kavach-echo",
            "messages": [{"role": "user", "content": source}]})
        document = api.post("/v1/files", headers=auth, data={"purpose": "user_data"},
                            files={"file": ("note.txt", source, "text/plain")})
        assert result.status_code == document.status_code == 422
        assert "GARNET-8016" not in result.text + document.text
        assert not local.requests
