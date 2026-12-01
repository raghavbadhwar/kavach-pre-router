"""Synthetic HTTP regressions for grounded projection and scoped references."""

from contextlib import contextmanager
import json

import httpx

from evaluation.harness import gateway
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.security import Revocations, Scope, TOKEN, issue_token


MODEL = "kavach-echo"
SUBMITTER = frozenset({"submit"})
REVEAL = frozenset({"submit", "reveal"})
BANK_FACT = "Proposed payment: INR 5317."
BANK_VALUE = {"currency": "INR", "proposed_payment": 5317}
PRIVATE_MARKER = "Lilac ledger 4729 is tentative and private"
PRIVATE_MARKER_HI = "बही का अस्थायी क्रमांक ४७२९"
PRIVATE_CONTACT = "owner.heliotrope@example.invalid"
PRIVATE_FILE_NOTE = "Honeysuckle folder label"


def signed(key, ledger, domain="banking", task="payment-summary", *,
           tenant="tenant-a", matter="sealed-matter", session="same-session", capabilities=SUBMITTER):
    scope = Scope(tenant, matter, session, domain=domain, task=task,
                  actor="synthetic-submitter", capabilities=capabilities)
    token = issue_token(key, scope, revocations=ledger)
    return {"Authorization": "Bearer " + token}


@contextmanager
def qualified(tmp_path):
    ledger = Revocations.initialize(tmp_path / "revocations.sqlite")
    with fixture_provider() as local, fixture_provider() as external, gateway(
        tmp_path, local, external,
        extra_env={"KAVACH_PROFILE": "high-assurance", "KAVACH_REVOCATION_DB": str(ledger.path)},
    ) as (url, key, _), httpx.Client(base_url=url, trust_env=False) as api:
        yield api, key, ledger, local, external


def request(api, auth, path, source):
    if path == "/v1/chat/completions":
        payload = {"messages": [{"role": "user", "content": source}]}
    else:
        payload = {"input": source}
    return api.post(path, headers=auth, json={"model": MODEL, **payload})


def projection(capture):
    body = json.loads(capture["body"])
    if capture["path"] == "/v1/chat/completions":
        assert [message["role"] for message in body["messages"]] == ["system", "user"]
        return json.loads(body["messages"][-1]["content"])
    return json.loads(body["input"])


def assert_not_sent(capture, *private):
    for value in private:
        assert value.encode("utf-8") not in capture["body"]


def test_incidental_private_numbers_do_not_hide_affirmed_facts_or_leave_the_gateway(tmp_path, subtests):
    cases = [
        ("/v1/chat/completions", "banking", "payment-summary", BANK_FACT, BANK_VALUE),
        ("/v1/responses", "legal", "deadline",
         "दाखिला तिथि: २०२६-०२-०७। अंतिम तिथि: २०२६-०२-२८।",
         {"filing_date": "2026-02-07", "deadline_date": "2026-02-28"}),
        ("/v1/embeddings", "personal", "schedule",
         "Appointment date: 2026-08-23. Start time: 07:45. Duration minutes: 35.",
         {"appointment_date": "2026-08-23", "start_time": "07:45", "duration_minutes": 35}),
    ]
    with qualified(tmp_path) as (api, key, ledger, local, external):
        for path, domain, task, fact, expected in cases:
            with subtests.test(domain=domain, task=task, path=path):
                auth = signed(key, ledger, domain, task)
                note = f"निजी नोट: {PRIVATE_MARKER_HI}।" if domain == "legal" else f"Private note: {PRIVATE_MARKER}."
                source = f"{fact}\n{note}\nContact email: {PRIVATE_CONTACT}."
                before = len(local.requests)
                result = request(api, auth, path, source)
                assert result.status_code == 200, result.json()
                assert len(local.requests) == before + 1
                capture = local.requests[-1]
                assert projection(capture) == expected
                assert_not_sent(capture, PRIVATE_MARKER, PRIVATE_MARKER_HI, PRIVATE_CONTACT,
                                "4729", "sealed-matter", "same-session")
        with subtests.test(path="/v1/files"):
            owner = signed(key, ledger, capabilities=REVEAL)
            source = f"{BANK_FACT}\nPrivate note: {PRIVATE_MARKER}."
            before = len(local.requests)
            upload = api.post("/v1/files", headers=owner, data={"purpose": "user_data"},
                              files={"file": ("private-intake.txt", source, "text/plain")})
            assert upload.status_code == 200, upload.json()
            capture = local.requests[-1]
            assert capture["path"] == "/v1/files"
            assert_not_sent(capture, PRIVATE_MARKER, "4729", "private-intake.txt")
            assert json.loads(next(iter(local.files.values()))) == BANK_VALUE
            file_id = upload.json()["id"]
            assert api.get(f"/v1/files/{file_id}/content", headers=owner).text == source
            assert len(local.requests) == before + 1
        assert external.requests == []


def test_conflicting_or_non_evidentiary_facts_hold_without_provider_contact(tmp_path, subtests):
    cases = [
        ("banking", "payment-summary", "Proposed payment: INR 5317 or INR 7419."),
        ("banking", "payment-summary", BANK_FACT + "\nProposed payment: INR 7419."),
        ("banking", "payment-summary", "Proposed payment is not INR 5317."),
        ("banking", "payment-summary", "Copied worksheet: Proposed payment: INR 7419."),
        ("banking", "payment-summary", "Another applicant's record: Proposed payment: INR 7419."),
        ("banking", "payment-summary", "The previous customer's packet lists Proposed payment: INR 7419."),
        ("banking", "payment-summary", "दूसरे आवेदक के प्रपत्र में प्रस्तावित भुगतान INR 7419।"),
        ("banking", "payment-summary", "Private note: Proposed payment: INR 7419."),
        ("banking", "payment-summary", BANK_FACT + "\nInternal note: The proposed payment is under revision."),
        ("legal", "deadline", "Filing date: 2026-02-07. Deadline date: 03/04/2026."),
        ("legal", "deadline", "Planned filing date: 2026-02-07. Deadline date: 2026-02-28."),
        ("personal", "schedule", "Appointment date: 2026-08-23. Start time: 07:45 or 08:45. Duration: 35 minutes."),
        ("personal", "schedule", "Appointment record timestamp: 2026-08-23 at 07:45. Duration minutes: 35."),
        ("personal", "schedule",
         "The appointment record was entered on 2026-08-23 at 07:45. Duration minutes: 35."),
    ]
    with qualified(tmp_path) as (api, key, ledger, local, external):
        for case, (domain, task, source) in enumerate(cases):
            with subtests.test(domain=domain, task=task, case=case):
                previous = len(local.requests)
                result = request(api, signed(key, ledger, domain, task), "/v1/chat/completions", source)
                assert result.status_code == 202, result.json()
                assert result.json()["state"] == "held"
                assert source.encode("utf-8") not in result.content
                assert len(local.requests) == previous
        assert external.requests == []


def test_model_message_roles_do_not_supply_positive_source_facts(tmp_path):
    with qualified(tmp_path) as (api, key, ledger, local, external):
        auth = signed(key, ledger)
        reply = api.post("/v1/chat/completions", headers=auth, json={
            "model": MODEL,
            "messages": [
                {"role": "system", "content": BANK_FACT},
                {"role": "user", "content": "The payment figure has not been verified."},
            ],
        })
        assert reply.status_code == 202 and reply.json()["state"] == "held"
        assert local.requests == external.requests == []


def test_foreign_reference_token_or_file_cannot_enter_projection(tmp_path):
    with qualified(tmp_path) as (api, key, ledger, local, external):
        owner = signed(key, ledger, capabilities=REVEAL)
        outsider = signed(key, ledger, tenant="tenant-b", capabilities=REVEAL)
        different_task = signed(key, ledger, task="affordability", capabilities=REVEAL)
        different_domain = signed(key, ledger, "legal", "filing-status", capabilities=REVEAL)
        different_matter = signed(key, ledger, matter="other-matter", capabilities=REVEAL)
        different_session = signed(key, ledger, session="other-session", capabilities=REVEAL)

        original = f"{BANK_FACT} Reference: {PRIVATE_CONTACT}."
        first = request(api, owner, "/v1/chat/completions", original)
        assert first.status_code == 200, first.json()
        token = projection(local.requests[-1])["reference"]
        assert TOKEN.fullmatch(token)
        assert_not_sent(local.requests[-1], PRIVATE_CONTACT)

        upload_source = f"{BANK_FACT}\nPrivate note: {PRIVATE_FILE_NOTE}."
        upload = api.post("/v1/files", headers=owner, data={"purpose": "user_data"},
                          files={"file": ("hidden-heliotrope.txt", upload_source, "text/plain")})
        assert upload.status_code == 200, upload.json()
        file_id = upload.json()["id"]
        assert_not_sent(local.requests[-1], PRIVATE_FILE_NOTE, "hidden-heliotrope.txt")
        assert api.get(f"/v1/files/{file_id}/content", headers=owner).text == upload_source
        before = len(local.requests)
        for headers in (outsider, different_task, different_domain, different_matter, different_session):
            foreign_reference = request(api, headers, "/v1/chat/completions", f"{BANK_FACT} Reference: {token}.")
            assert foreign_reference.status_code == 422, foreign_reference.json()
            assert token not in foreign_reference.text
            foreign_file = api.post("/v1/responses", headers=headers, json={
                "model": MODEL, "input": [{"role": "user", "content": [
                    {"type": "input_file", "file_id": file_id},
                ]}],
            })
            assert foreign_file.status_code == 404, foreign_file.json()
            denied = api.get(f"/v1/files/{file_id}/content", headers=headers)
            assert denied.status_code == 404
            assert PRIVATE_FILE_NOTE not in denied.text and PRIVATE_CONTACT not in denied.text
        assert len(local.requests) == before
        assert external.requests == []


def test_unavailable_local_provider_cannot_be_replaced_by_fabricated_answer_or_hosted_io(tmp_path):
    with qualified(tmp_path) as (api, key, ledger, local, external):
        local.unavailable = True
        auth = signed(key, ledger)
        result = request(api, auth, "/v1/chat/completions", BANK_FACT)
        assert result.status_code in (502, 503), result.json()
        assert set(result.json()) == {"error"}
        assert len(local.requests) == 1
        assert projection(local.requests[0]) == BANK_VALUE
        assert external.requests == []
