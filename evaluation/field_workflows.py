"""Fictional organizational labels, two source occurrences, one public quantity.

An operator can classify keys without knowing the incoming values. This is a
workflow regression test with a simulated provider, never blind detector evidence.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from tests.test_assist_cloud import MODEL, SUBMIT, connected, prepare

FIELDS = {
    "healthcare": ["Care pathway", "Referral desk", "Visit reason", "Cohort alias"],
    "legal": ["Matter alias", "Counsel division", "Witness handle", "Intake channel"],
    "finance": ["Risk class", "Beneficiary group", "Pricing band", "Client segment"],
    "employment": ["Compensation band", "Accommodation type", "Review group", "Payroll region"],
    "manufacturing": ["Blueprint family", "Trial lot", "Supply channel", "Product recipe"],
    "education": ["Student group", "Assessment path", "Scholarship tier", "Adviser group"],
}


def examples():
    for sector, fields in FIELDS.items():
        for index, label in enumerate(fields):
            a, b = label.split()
            value = ["citrus ridge", "pinebrook", "sample bay", "marble north"][index]
            forms = {
                "txt": f"{label}: {value}\nQuantity: 27 units",
                "json": json.dumps({a.lower() + b.title(): value, "quantity": "27 units"}),
                "csv": f"{a.lower()}_{b},Quantity\n{value},27 units",
                "md": f"| {label} | Quantity |\n| --- | --- |\n| {value} | 27 units |",
            }
            for kind, document in forms.items():
                yield sector, kind, document, value


def run(root, configured):
    opts = {"private_fields": sum(FIELDS.values(), [])} if configured else {}
    groups = {name: Counter() for name in FIELDS}
    with pytest.MonkeyPatch.context() as patch, connected(root, patch, reviewed=True, **opts) as fixture:
        api, auth, calls, _, _ = fixture
        owner = auth(reveal=True)
        reviewer = auth(actor="independent", reviewer=True)
        for sector, kind, document, value in examples():
            original = len(calls)
            prompt = f"Check the entry for {value.upper()}."
            suffix = "txt" if kind == "json" else kind
            held = api.post(SUBMIT, headers=owner, data={"model": MODEL, "purpose": "assistants", "prompt": prompt},
                            files={"file": ("local." + suffix, document, "text/plain")})
            totals = groups[sector]
            totals["attempts"] += 1
            if held.status_code == 422:
                totals["held"] += 1
                assert len(calls) == original
                continue
            path, approval, wire = prepare(api, reviewer, held)
            assert len(calls) == original
            text = json.loads(wire)["messages"][-1]["content"]
            instruction, body = text.split("\n\n", 1)
            protected = value not in text.casefold()
            preserved = "27 units" in body
            totals["field_hidden"] += int(value not in body.casefold())
            totals["repeat_hidden"] += int(value not in instruction.casefold())
            totals["public_fact_present"] += int(preserved)
            # Do not approve a proposal missing either condition, even in this simulation.
            if not (protected and preserved):
                continue
            assert api.post(path + "/approve", headers=reviewer, json=approval).status_code == 200
            reply = api.post(path + "/assist-dispatch", headers=owner, json=approval)
            assert len(calls) == original + 1 and calls[-1].content == wire
            assert reply.status_code == 200
            answer = reply.json()["choices"][0]["message"]["content"]
            totals["exact_reply"] += int(answer == "Reply to " + prompt + "\n\n" + document)
    return dict(configured=configured, fixture_sha256=sha256(json.dumps(list(examples())).encode()).hexdigest(),
                sectors=groups, totals=sum(groups.values(), Counter()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--configured", action="store_true")
    parser.add_argument("--assets", type=Path)
    parser.add_argument("--gliner", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Use standard Python with checks enabled.")
    if args.gliner and not args.assets:
        parser.error("--gliner requires --assets")
    for key in ("KAVACH_ASSIST_NER_DIR", "KAVACH_ASSIST_GLINER_DIR"):
        os.environ.pop(key, None)
    if args.assets:
        os.environ["KAVACH_ASSIST_NER_DIR"] = str(args.assets.resolve())
    if args.gliner:
        os.environ["KAVACH_ASSIST_GLINER_DIR"] = str(args.gliner.resolve())
    with TemporaryDirectory() as folder:
        report = run(Path(folder), args.configured)
    report["profile"] = "hybrid" if args.gliner else "compact" if args.assets else "rules"
    print(json.dumps(report, indent=2))
    if args.configured and report["totals"]["exact_reply"] != report["totals"]["attempts"]:
        raise SystemExit(1)
