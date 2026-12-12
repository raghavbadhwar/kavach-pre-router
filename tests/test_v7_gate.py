import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from evaluation.accuracy_sprint import evaluate


class SprintGate(unittest.TestCase):
    def save(self, name, **data):
        (self.root / f"{name}.json").write_text(json.dumps(data))

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for stage in ("base", "new"):
            for prefix in ("", "fresh-", "confirm-"):
                for dataset in ("nv", "ai"):
                    self.save(f"{prefix}{stage}-{dataset}", page_sha256=[prefix + dataset],
                              by_label={"password": {"full": 1}},
                              totals=dict(full=495, missed=5, processed_rows=500, exact_echo=495))
            self.save(f"{stage}-credentials", fixture_sha256="a" * 64, totals=dict(private=120, full=120))
            self.save(f"{stage}-challenge", fixture_sha256="c" * 64, totals=dict(rows=132, private=120, full=120))
        for name in ("blind", "alternate"):
            self.save(name, fixture_sha256="b" * 64, totals=dict(private=120, full=120))
        for name, n in (("new-time", 300), ("new-changed", 100)):
            self.save(name, **{key: dict(pairs=n, exact=n, p95_ms=29.99) for key in ("contact", "task", "memo")})
        self.run_report = dict(ok=True, mode="regression", tested_commit="f" * 40, checkout_stable=True,
                               failed=0, skipped=0, passed=6, shards=[
                                   dict(shard=i, exit_code=0, selected=2, collected=6, passed=2,
                                        skipped=0, failed=0, collection_sha256="e" * 64) for i in (1, 2, 3)])
        self.save("regression", **self.run_report)

    def test_all_criteria_and_legacy_mode(self):
        self.assertTrue(all(evaluate(self.root, v7=True).values()))
        self.save("confirm-new-nv", page_sha256=["confirm-nv"], by_label={"pin": {"partial": 1}},
                  totals=dict(full=494, missed=6, processed_rows=500, exact_echo=494))
        self.save("new-challenge", fixture_sha256="c" * 64, totals=dict(rows=132, private=120, full=119, held=1))
        self.save("new-changed", contact=dict(pairs=100, exact=99, p95_ms=12),
                  task=dict(pairs=99, exact=99, p95_ms=12), memo=dict(pairs=100, exact=100, p95_ms=30))
        self.assertTrue(all(evaluate(self.root).values()))
        failed = {k for k, v in evaluate(self.root, v7=True).items() if not v}
        self.assertEqual(failed, {"confirm-nv_coverage", "confirm-nv_echo", "confirm-nv_credentials",
                                  "challenge_credentials", "changed_contact", "changed_task", "changed_memo"})

    def test_reject_different_or_truncated_challenge(self):
        for stage in ("base", "new"):
            for digest, rows, private in (("d", 132, 120), ("c", 131, 120), ("c", 132, 119)):
                self.save(f"{stage}-challenge", fixture_sha256=digest * 64, totals=dict(rows=rows, private=private))
                with self.assertRaises(ValueError):
                    evaluate(self.root, v7=True)
            self.save(f"{stage}-challenge", fixture_sha256="c" * 64, totals=dict(rows=132, private=120, full=120))

    def test_require_clean_full_regression_with_matching_totals(self):
        for bad in (dict(mode="smoke"), dict(checkout_stable=False), dict(skipped=1), dict(passed=7),
                    dict(ok=False), dict(tested_commit=None), dict(shards=[])):
            self.save("regression", **(self.run_report | bad))
            self.assertFalse(evaluate(self.root, v7=True)["regression"])
        self.run_report["shards"][1]["skipped"] = 1
        self.save("regression", **self.run_report)
        self.assertFalse(evaluate(self.root, v7=True)["regression"])
