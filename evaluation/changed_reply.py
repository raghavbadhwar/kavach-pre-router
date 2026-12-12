"""Offline non-echo Chat Completions challenge. Run from a Kavach checkout."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx

from kavach_prerouter.protection import TOKEN
from tests.test_assist_sdk import MODEL, assist, credential, message

# Fixed fictional prompts. Each asks for the private reference and a public count.
CASES = (
    ("Email", "marigold@example.invalid", "Reserve 14 places"),
    ("Email", "dev-team+shipping@example.invalid", "Ship 21 cartons"),
    ("Contact email", "dispatch.47@example.invalid", "Prepare 17 invoices"),
    ("Recipient email", "support_desk@example.invalid", "Replace 11 headsets"),
    ("Phone", "202-555-0163", "Confirm 15 bookings"),
    ("Phone number", "(202) 555-0138", "Deliver 12 baskets"),
    ("Mobile", "+1 202 555 0187", "Schedule 13 calls"),
    ("Customer ID", "CUST-98437", "Reprint 19 badges"),
    ("Employee ID", "EMP-71365", "Issue 16 tickets"),
    ("Patient name", "Ellis Reed", "Book 18 visits"),
    ("Full name", "Talia Moss", "Assign 22 volunteers"),
    ("Account number", "829300452181", "Verify 31 payments"),
    ("Passport number", "F9481627", "Arrange 24 seats"),
    ("Medical record number", "MRN-057292", "Review 23 records"),
    ("Username", "reed_fixture72", "Enable 25 licenses"),
    ("Username", "staging_harbor33", "Restore 36 entries"),
    ("Vehicle registration", "AB19XYZ", "Allocate 28 vouchers"),
    ("Device ID", "TEST-792856", "Replace 27 sensors"),
    ("Policy number", "SIM-871562", "Print 32 copies"),
    ("Member ID", "MBR-092186", "Prepare 26 passes"),
)


def answer(reference, count):
    return f"Confirmed {count} items for {reference}."


def respond(source, files, mode):
    # The provider sees only the actual JSON message forwarded by the gateway.
    ref, _, task = source["content"].partition("\n")
    tokens = TOKEN.findall(ref)
    quantity = re.search(r"\b[0-9]+\b", TOKEN.sub("", task))
    if not tokens or not quantity:
        return ["Missing reference or quantity."]
    token = tokens[-1]
    if mode == "modified":
        token = token[:-2] + ("a" if token[-2] != "a" else "b") + ">"
    if mode == "unissued":
        token = "<KAVACH_" + "0" * 32 + ">"
    return [answer(token, quantity[0])]


def run(api, auth, provider, mode, role, case, counts):
    label, secret, task = case
    text = f"{label}: {secret}\n{task}. Confirm the quantity and quote the reference above."
    before = len(provider.requests)
    with patch("evaluation.synthetic_provider.text_values", side_effect=lambda s, f: respond(s, f, mode)):
        result = api.post("/v1/chat/completions", headers=auth, json={"model": MODEL, "messages": [message(text)]})
    counts["attempts"] += 1
    if len(provider.requests) != before + 1:
        return
    wire = provider.requests[-1]["body"].decode()
    sent = json.loads(wire)["messages"][-1]["content"]
    ref, _, action = sent.partition("\n")
    tokens = TOKEN.findall(ref)
    # Require a whole-value substitution. Treat altered field names conservatively.
    masked = bool(tokens) and ref == f"{label}: {tokens[-1]}" and secret not in wire
    count = re.search(r"\d+", task)[0]
    counts["one_dispatch"] += 1
    counts["raw_value_absent"] += int(secret not in wire)
    counts["exact_reference_mask"] += int(masked)
    value = ref.partition(": ")[2]
    counts["value_only_one_token"] += int(bool(TOKEN.fullmatch(value)) and secret not in wire)
    counts["public_count_retained"] += int(bool(re.search(rf"\b{count}\b", TOKEN.sub("", action))))
    if mode != "valid":
        rejected = (tokens and result.status_code == 502 and secret not in result.text
                    and result.json()["error"]["code"] == "unapproved_reply_placeholder")
        counts[mode + "_rejected"] += int(bool(rejected))
    elif result.status_code == 200 and tokens:
        body = result.json()
        observed = body["choices"][0]["message"]["content"]
        expected = answer(secret if role == "human" else tokens[-1], count)
        state = "restored" if role == "human" else "masked"
        counts["exact_reply"] += int(observed == expected and body["kavach_verification"]["state"] == state)
        if role == "agent":
            counts["agent_raw_value_absent"] += int(secret not in result.text)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--assets", required=True, type=Path)
    os.environ["KAVACH_ASSIST_NER_DIR"] = str(parser.parse_args().assets.resolve())
    results = {}
    with TemporaryDirectory() as tmp, assist(Path(tmp), ner_profile="compact") as (url, key, ledger, provider):
        with httpx.Client(base_url=url, trust_env=False, timeout=20) as api:
            for role in ("human", "agent"):
                auth = {"Authorization": "Bearer " + credential(key, ledger, actor=role, reveal=role == "human")}
                results[role] = Counter()
                for case in CASES:
                    run(api, auth, provider, "valid", role, case, results[role])
                results[role + "_invalid"] = Counter()
                for mode in ("modified", "unissued"):
                    run(api, auth, provider, mode, role, CASES[0], results[role + "_invalid"])
    print(json.dumps(results, indent=2))
    for role in ("human", "agent"):
        invalid = results[role + "_invalid"]
        if (invalid["modified_rejected"] != 1 or invalid["unissued_rejected"] != 1
                or invalid["value_only_one_token"] != 2):
            raise SystemExit(1)
        for key in ("value_only_one_token", "public_count_retained", "exact_reply"):
            if results[role][key] != len(CASES):
                raise SystemExit(1)
    if results["agent"]["agent_raw_value_absent"] != len(CASES):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
