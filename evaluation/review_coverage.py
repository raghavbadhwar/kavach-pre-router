"""Score offline human-review previews. No approval, dispatch or raw text output."""
import argparse
import asyncio
from collections import Counter
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from unittest.mock import patch

from evaluation.accuracy_sprint import CREDENTIAL_LABELS
from evaluation.english_coverage import Capture
from kavach_prerouter.assist import Assistant, MODEL
from kavach_prerouter.connected_provider import ConnectedProvider
from kavach_prerouter.errors import GatewayError
from kavach_prerouter.revocations import Revocations
from kavach_prerouter.security import Scope, authenticate, issue_token


class PreviewOnly:
    def hold(self, scope, *, operation, **kwargs):
        return operation


def validate(rows, seen):
    if not rows:
        raise ValueError("Empty sample")
    for entry in rows:
        row = entry["row"]
        text = row["source_text"]
        if (entry["truncated_cells"] or row["language"] != "en" or not row["privacy_mask"]
                or not text or text in seen):
            raise ValueError("Incomplete, non-English or repeated sample")
        seen.add(text)
        for item in row["privacy_mask"]:
            a, b = item["start"], item["end"]
            if (type(a) is not int or type(b) is not int or not 0 <= a < b <= len(text) or text[a:b] != item["value"]
                    or not re.fullmatch(r"[A-Za-z0-9_ -]{1,64}", item["label"])):
                raise ValueError("Invalid label or span")


def counts(rows, app, owner, reviewer, *, declared=False):
    totals, labels, elapsed, outcomes = Counter(), {}, [], []
    for entry in rows:
        row = entry["row"]
        text = row["source_text"]
        totals["inputs"] += 1
        app.vault.hidden = None
        options = {}
        if declared:
            # Explicit upper bound for applications with known fields. No label
            # positions, record metadata or type information enter the request.
            options["sensitive_values"] = list(dict.fromkeys(item["value"] for item in row["privacy_mask"]))
        start = perf_counter_ns()
        try:
            op = app.hold(owner, PreviewOnly(), "synthetic", MODEL, text, **options)
            wire = app.proposal(reviewer, op).content
        except GatewayError as error:
            if error.status == 400 and declared and error.code == "invalid_sensitive_values":
                totals["unsupported_declarations"] += 1
            elif error.status != 422:
                raise
            totals["guard_holds" if error.code == "egress_privacy_hold" else "source_holds"] += 1
            totals["held_labels"] += len(row["privacy_mask"])
            outcomes.append("H" * len(row["privacy_mask"]))
            continue
        elapsed.append((perf_counter_ns() - start) / 1e6)
        sent = json.loads(wire)["messages"][-1]["content"]
        if sent != op["masked_prompt"] or app.vault.hidden is None:
            raise ValueError("Unverified preview")
        restored = app.vault.restore(owner, sent, release_id=op["task_id"])
        totals["exact_restore"] += int(restored == text)
        hidden = app.vault.hidden
        protected = set()
        statuses = []
        for item in row["privacy_mask"]:
            label = item["label"].lower()
            span = set(range(item["start"], item["end"]))
            protected.update(span)
            state = "full" if span <= hidden else "partial" if span & hidden else "missed"
            labels.setdefault(label, Counter())[state] += 1
            totals[state] += 1
            statuses.append(state[0].upper())
            if label in CREDENTIAL_LABELS:
                totals["credentials"] += 1
                totals["credential_gaps"] += int(state != "full")
        totals["previews"] += 1
        outcomes.append("".join(statuses))
        totals["complete"] += int(all(s == "F" for s in statuses))
        totals["other_chars"] += len(text) - len(protected)
        totals["other_chars_hidden"] += len(hidden - protected)
    elapsed.sort()
    times = {f"p{p}_ms": round(elapsed[(p * len(elapsed) - 1) // 100], 3) if elapsed else None
             for p in (50, 95)}
    return dict(totals=totals, by_label=labels, outcomes=outcomes, **times)


def targets(t):
    n = t["previews"]
    labels = t["full"] + t["partial"] + t["missed"]
    return dict(completion=0 < 95 * t["inputs"] <= 100 * n,
                documents=0 < 99 * n <= 100 * t["complete"],
                coverage=0 < 99 * labels <= 100 * t["full"],
                credentials=t["credentials"] > 0 and not t["credential_gaps"],
                restore=n > 0 and t["exact_restore"] == n,
                utility_proxy=0 <= 20 * t["other_chars_hidden"] <= t["other_chars"])


def run(pages, root, *, declared=False):
    def actor(name, caps):
        key = b"s" * 32
        claims = Scope("demo", "matter", "session", domain="privacy", task="assist",
                       policy="CLOUD_ALLOWED", actor=name, application="desk", capabilities=frozenset(caps))
        return authenticate(key, "Bearer " + issue_token(key, claims, revocations=ledger), ledger)

    seen = set()
    policy = root / "policy"
    policy.write_text(json.dumps(dict(schema_version=1, applications=["desk"], local_model="demo",
                                      ner_profile="compact", cloud=dict(model="example/fixture",
                                      provider="example", applications=["desk"], reviewed_text=True, templates=[]))))
    policy.chmod(0o600)
    with closing(Revocations.initialize(root / "ledger")) as ledger:
        owner, reviewer = actor("owner", ["submit", "reveal"]), actor("reviewer", ["review"])
        vault = Capture(root / "vault", b"v" * 32, revocations=ledger)
        provider = ConnectedProvider("fictional", "example", "example/fixture")
        try:
            with patch.object(ConnectedProvider, "from_env", return_value=provider):
                app = Assistant(policy, None, vault, None)
            for page in pages:
                raw = page.read_bytes()
                rows = json.loads(raw)["rows"]
                validate(rows, seen)
                result = counts(rows, app, owner, reviewer, declared=declared)
                if not declared:
                    result["targets"] = targets(result["totals"])
                yield dict(sha256=hashlib.sha256(raw).hexdigest(), **result)
        finally:
            asyncio.run(provider.aclose())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pages", type=Path, nargs="+")
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--gliner", type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--all-declared", action="store_true", help="Diagnostic with every annotated value supplied")
    modes.add_argument("--paired", action="store_true", help="Include per-label F/P/M/H flags for paired synthetic tests")
    args = parser.parse_args()
    os.environ["KAVACH_ASSIST_NER_DIR"] = str(args.assets.resolve())
    os.environ.pop("KAVACH_ASSIST_GLINER_DIR", None)
    if args.gliner:
        os.environ["KAVACH_ASSIST_GLINER_DIR"] = str(args.gliner.resolve())
    with TemporaryDirectory() as directory:
        results = list(run(args.pages, Path(directory), declared=args.all_declared))
    if not args.paired:
        for result in results:
            del result["outcomes"]
    profile = "hybrid" if args.gliner else "compact"
    if args.all_declared:
        print(json.dumps(dict(profile="label-assisted-" + profile, automatic_evidence=False, pages=results), indent=2))
        raise SystemExit(0 if all(r["totals"]["previews"] == r["totals"]["complete"]
                                  == r["totals"]["exact_restore"] > 0 for r in results) else 1)
    print(json.dumps(dict(profile=profile, pages=results), indent=2))
    raise SystemExit(0 if all(all(r["targets"].values()) for r in results) else 1)
