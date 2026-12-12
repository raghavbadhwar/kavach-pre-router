"""Offline diagnostic of the assistant masking and reply checks on synthetic text."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

from evaluation.v5_cases import COUNT, cases, fingerprint
from kavach_prerouter import codex_privacy as privacy
from kavach_prerouter.errors import GatewayError
from kavach_prerouter.protection import TOKEN

FROZEN = "00be4c8a47c8a87cf4a6a30d670ec0d303ce06f72151fdcded3728b9e0bf29b6"


class Capture:
    """One-use in-memory text-plan recorder, no production storage or authorization."""

    def __init__(self):
        self.values = {}
        self.hidden = set()

    def apply_plan(self, scope, plan, *, release_id):
        self.hidden = {i for a, b in plan.ranges for i in range(a, b)}

        def token(value, _name):
            key = f"<KAVACH_{len(self.values) + 1:032x}>"
            self.values[key] = value
            return key

        return plan.render(token)

    def restore(self, scope, text, *, release_id):
        return TOKEN.sub(lambda m: self.values[m[0]], text)


def source_hash():
    digest = sha256()
    for path in sorted(Path(privacy.__file__).parent.rglob("*.py")):
        digest.update(path.name.encode() + b"\0" + path.read_bytes())
    return digest.hexdigest()


def evaluate():
    if fingerprint() != FROZEN:
        raise ValueError("Fixture fingerprint mismatch")
    runtime = source_hash()
    scope = SimpleNamespace(capabilities={"reveal"})
    totals, holds = Counter(), Counter()
    by_label, by_format, by_industry = (defaultdict(Counter) for _ in range(3))
    for industry, form, text, spans, controls in cases():
        vault = Capture()
        row = Counter(rows=1, sensitive_rows=int(bool(spans)), neutral_rows=int(not spans),
                      required=len(spans), control_values=len(controls))
        try:
            masked = privacy.mask_prompt(scope, "diagnostic", text, [], vault)
        except GatewayError as exc:
            holds[exc.code] += 1
            row["held_rows"] = 1
            row["held_spans"] = len(spans)
            for label, _, _ in spans:
                by_label[label]["held"] += 1
        else:
            row["processed_rows"] = 1
            row["processed_spans"] = len(spans)
            for label, start, end in spans:
                covered = sum(i in vault.hidden for i in range(start, end))
                kind = "full" if covered == end - start else "partial" if covered else "missed"
                by_label[label][kind] += 1
                row[kind] += 1
            row["controls_masked"] = sum(not vault.hidden.isdisjoint(range(a, b)) for a, b in controls)
            row["processed_controls"] = len(controls)
            row["neutral_changed"] = int(not spans and text != masked)
            row["neutral_processed"] = int(not spans)
            row["incomplete_rows"] = int(row["full"] < len(spans))
            try:
                answer = privacy.check_reply(scope, "diagnostic", masked, masked, vault)["answer"]
            except GatewayError as exc:
                row["reply_rejected"] = 1
                holds[f"reply:{exc.code}"] += 1
            else:
                row["exact_echo"] = int(answer == text)
                row["successful_rows"] = int(answer == text and not row["incomplete_rows"]
                                               and not row["controls_masked"] and not row["neutral_changed"])
        totals.update(row)
        by_format[form].update(row)
        by_industry[industry].update(row)
    if totals["rows"] != COUNT or runtime != source_hash():
        raise RuntimeError("Incomplete run or changing runtime")
    return dict(fixture_sha256=FROZEN, package_sha256=runtime, totals=totals, by_label=by_label,
                by_industry=by_industry, by_format=by_format, holds=holds)


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2, sort_keys=True))
