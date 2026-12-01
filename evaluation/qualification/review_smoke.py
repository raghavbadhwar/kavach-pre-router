"""Exercise automatic minimization and a two-person local review on real sockets."""

import argparse
import base64
import json
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from evaluation.qualification.model import MODEL_NAME, real_model
from evaluation.qualification.qualified_gateway import qualified_gateway
from evaluation.synthetic_provider import fixture_provider


CASES = (
    ("banking", "payment-summary", "currency: INR\nproposed_payment: 8147\nPrivate note: Cobalt confidant", "8147"),
    ("legal", "filing-status", "filing_date: 2026-10-14\nPrivate note: Cobalt confidant", "2026-10-14"),
    ("personal", "reminder", "appointment_date: 2026-11-13\nstart_time: 09:30\nPrivate note: Cobalt confidant", "09:30"),
)
CHAT = "/v1/chat/completions"


def headers(token):
    return {"Authorization": "Bearer " + token}


def run(assets=None):
    with ExitStack() as stack:
        directory = Path(stack.enter_context(TemporaryDirectory()))
        external = stack.enter_context(fixture_provider())
        model = MODEL_NAME if assets else "kavach-echo"
        local = stack.enter_context(real_model(assets, directory, slots=1, threads=2) if assets else fixture_provider())
        url, credential, _ = stack.enter_context(qualified_gateway(directory, local, external, model=model))
        api = stack.enter_context(httpx.Client(base_url=url, trust_env=False, timeout=125.0))
        events = []

        def chat(text):
            return {"model": model, "messages": [{"role": "user", "content": text}]}

        def count():
            return sum(request["path"] == CHAT for request in local.requests)

        for domain, task, text, needed in CASES:
            token = credential(domain, task, "caseworker", {"submit"})
            before = count()
            reply = api.post(CHAT, json=chat(text), headers=headers(token))
            assert reply.status_code == 200 and count() == before + 1, (domain, reply.status_code)
            body = local.requests[-1]["body"].decode()
            answer = reply.json()["choices"][0]["message"]["content"]
            assert needed in body and "Cobalt confidant" not in body
            events.append({"domain": domain, "task": task, "request_utf8": body, "answer": answer})

        domain, task, edit, _ = CASES[0]
        submitter = headers(credential(domain, task, "caseworker", {"submit"}))
        reviewer = headers(credential(domain, task, "local-officer", {"review", "reveal"}))
        outsider = headers(credential(domain, task, "other-officer", {"review", "reveal"}, tenant="tenant-beta"))
        before = count()
        held = api.post(CHAT, json=chat("Cobalt confidant. The proposed payment is disputed."), headers=submitter)
        assert held.status_code == 202 and count() == before, held.status_code
        meta = held.json()
        path = "/internal/v1/reviews/" + meta["review_id"]
        assert api.get(path, headers=outsider).status_code in (403, 404)
        original = api.get(path, headers=reviewer)
        assert original.status_code == 200 and "Cobalt confidant" in original.text
        preview = api.put(path, json={"version": meta["version"], "text": edit}, headers=reviewer)
        assert preview.status_code == 200, preview.status_code
        state = preview.json()
        packet = {"version": state["version"], "sha256": state["sha256"]}
        inspected = base64.b64decode(state["bytes_b64"], validate=True)
        assert b"Cobalt confidant" not in inspected and b"8147" in inspected
        approval = api.post(path + "/approve", json=packet, headers=reviewer)
        assert approval.status_code == 200 and count() == before, approval.status_code
        packet["version"] = approval.json()["version"]
        dispatch = api.post(path + "/dispatch", json=packet, headers=submitter)
        assert dispatch.status_code == 200 and count() == before + 1, dispatch.status_code
        assert local.requests[-1]["body"] == inspected
        duplicate = api.post(path + "/dispatch", json=packet, headers=submitter)
        assert duplicate.status_code in (404, 409) and count() == before + 1
        assert not external.requests
        operator = headers(credential(domain, task, "diagnostics", {"operate"}))
        diagnostics = api.get("/internal/v1/diagnostics", headers=operator)
        assert diagnostics.status_code == 200, diagnostics.status_code
        audit_log = (directory / "gateway.log").read_text()
        assert "Cobalt confidant" not in audit_log
        audit = [json.loads(line.split("kavach.audit ", 1)[1])
                 for line in audit_log.splitlines() if "kavach.audit " in line]
        assert {"held", "approved"} <= {e["outcome"] for e in audit if e["event"] == "review"}
    return {"model": model, "automatic_cases": events, "review": {"initial_http": 202, "edited_http": 200,
            "approved_http": 200, "sent_bytes_equal_inspection": True, "duplicate_http": duplicate.status_code},
            "unapproved_provider_calls": 0, "external_calls": 0, "diagnostics": diagnostics.json(), "audit": audit}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    text = json.dumps(run(args.assets), indent=2, ensure_ascii=False) + "\n"
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
