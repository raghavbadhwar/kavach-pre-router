"""Measure full-span masking offline on AI4Privacy English dataset viewer pages."""
import hashlib
import json
from collections import Counter
from pathlib import Path
import argparse
from time import perf_counter_ns
from tempfile import TemporaryDirectory

from kavach_prerouter.assist import _prepare, MODEL
from kavach_prerouter.assist_policy import AssistPolicy
from kavach_prerouter.codex_privacy import check_reply
from kavach_prerouter.errors import GatewayError
from kavach_prerouter.egress_guard import check_egress
from kavach_prerouter.local_ner import load_ner
from kavach_prerouter.protocol import CHAT
from kavach_prerouter.revocations import Revocations
from kavach_prerouter.security import Scope, Vault, authenticate, issue_token


class Capture(Vault):
    def apply_plan(self, scope, plan, **kwargs):
        self.hidden = {i for start, end in plan.ranges for i in range(start, end)}
        return super().apply_plan(scope, plan, **kwargs)


def score(rows, scope, vault, policy, ner):
    totals = Counter()
    labels = {}
    times = []
    for i, data in enumerate(rows):
        row = data['row']
        text = row['source_text']
        assert row['language'] == 'en' and not data['truncated_cells']
        body = {'model': MODEL, 'messages': [{'role': 'user', 'content': text}]}
        vault.hidden = None
        start_ns = perf_counter_ns()
        try:
            release = f'sample/{bool(ner)}/{i}'
            payload, _, effective = _prepare(scope, policy, vault, release, CHAT, body, None, ner)
        except GatewayError:
            totals['held_rows'] += 1
            totals['held_labels'] += len(row['privacy_mask'])
            continue
        times.append((perf_counter_ns() - start_ns) / 1e6)
        masked = payload["messages"][1]["content"]
        try:
            reply = check_reply(scope, release, masked, masked, vault,
                                private_terms=effective.private_terms, ner=ner)
            totals["exact_echo"] += int(reply["answer"] == text)
        except GatewayError:
            totals["reply_rejected"] += 1
        protected = set()
        totals['processed_rows'] += 1
        full_row = True
        for item in row['privacy_mask']:
            start, end = item['start'], item['end']
            assert text[start:end] == item['value'] and start < end
            span = set(range(start, end))
            protected |= span
            result = 'full' if span <= vault.hidden else 'partial' if span & vault.hidden else 'missed'
            totals[result] += 1
            full_row &= result == "full"
            labels.setdefault(item['label'], Counter())[result] += 1
        # Shadow only. These checks never exclude rows from the masking metrics.
        try:
            check_egress(json.dumps(payload, ensure_ascii=False).encode(), effective.private_terms)
        except GatewayError as error:
            if error.code != "egress_privacy_hold":
                raise
            totals["guard_hold_full" if full_row else "guard_hold_incomplete"] += 1
        totals['fully_covered_rows'] += int(full_row)
        totals['other_chars'] += len(text) - len(protected)
        totals['other_chars_hidden'] += len(vault.hidden - protected)
    times.sort()
    return dict(totals=totals, by_label=labels, p95_prepare_ms=times[(95 * len(times) - 1) // 100] if times else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pages", type=Path, nargs="+")
    parser.add_argument("--assets", type=Path)
    args = parser.parse_args()
    rows, hashes = [], []
    for page in args.pages:
        raw = page.read_bytes()
        hashes.append(hashlib.sha256(raw).hexdigest())
        rows.extend(json.loads(raw)["rows"])
    if not rows or len({r["row_idx"] for r in rows}) != len(rows):
        parser.error("Supply nonempty, disjoint pages.")
    for data in rows:
        row = data["row"]
        if data["truncated_cells"] or row["language"] != "en" or any(
            not 0 <= i["start"] < i["end"] <= len(row["source_text"])
            or i["value"] != row["source_text"][i["start"]:i["end"]] for i in row["privacy_mask"]
        ):
            parser.error("Page contains an invalid row or offset.")
    with TemporaryDirectory() as d:
        root = Path(d)
        ledger = Revocations.initialize(root / 'ledger')
        try:
            key = b's' * 32
            claims = Scope('demo', 'matter', 'session', domain='privacy', task='assist',
                           actor='synthetic', application='desk', capabilities=frozenset({'submit', 'reveal'}))
            scope = authenticate(key, 'Bearer ' + issue_token(key, claims, revocations=ledger), ledger)
            vault = Capture(root / 'vault', b'v' * 32, revocations=ledger)
            path = root / 'policy'
            path.write_text(json.dumps(dict(schema_version=1, applications=['desk'], local_model='demo')))
            path.chmod(0o600)
            policy = AssistPolicy.load(path)
            ner = load_ner(args.assets) if args.assets else None
            result = score(rows, scope, vault, policy, ner)
            print(json.dumps(dict(page_sha256=hashes, **result), indent=2))
        finally:
            ledger.close()


if __name__ == '__main__':
    main()
