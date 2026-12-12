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
            for prefix in ("", "fresh-", "confirm-", "locked-"):
                for dataset in ("nv", "ai"):
                    self.save(f"{prefix}{stage}-{dataset}", page_sha256=[prefix + dataset],
                              by_label={"password": {"full": 1}},
                              totals=dict(full=495, missed=5, processed_rows=500, exact_echo=495,
                                          other_chars=100, other_chars_hidden=5))
            self.save(f"{stage}-credentials", fixture_sha256="a" * 64, totals=dict(private=120, full=120))
            self.save(f"{stage}-challenge", fixture_sha256="c" * 64, totals=dict(rows=132, private=120, full=120))
        for name in ("blind", "alternate"):
            self.save(name, fixture_sha256="b" * 64, totals=dict(private=120, full=120))
        for name, n in (("new-time", 300), ("new-changed", 100)):
            self.save(name, **{key: dict(pairs=n, exact=n, p95_ms=29.99) for key in ("contact", "task", "memo")})
        self.save("base-cli", calls=25, median_ms=400, p95_ms=500)
        self.save("new-cli", calls=25, median_ms=90, p95_ms=100)
        valid = dict(attempts=20, one_dispatch=20, public_count_retained=20, value_only_one_token=20,
                     raw_value_absent=20, exact_reply=20)
        invalid = dict(attempts=2, one_dispatch=2, value_only_one_token=2, modified_rejected=1, unissued_rejected=1)
        self.save("chat-new", human=valid, agent=dict(valid, agent_raw_value_absent=20),
                  human_invalid=invalid, agent_invalid=invalid)
        self.run_report = dict(ok=True, mode="regression", tested_commit="f" * 40, checkout_stable=True,
                               failed=0, skipped=0, passed=6, shards=[
                                   dict(shard=i, exit_code=0, selected=2, collected=6, passed=2,
                                        skipped=0, failed=0, collection_sha256="e" * 64) for i in (1, 2, 3)])
        self.save("regression", **self.run_report)

    def test_all_criteria_and_legacy_mode(self):
        self.assertTrue(all(evaluate(self.root, v7=True).values()))
        self.save("confirm-new-nv", page_sha256=["confirm-nv"], by_label={"pin": {"partial": 1}},
                  totals=dict(full=494, missed=6, processed_rows=500, exact_echo=494,
                              other_chars=100, other_chars_hidden=5))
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

    def test_v7_rejects_slower_cli_or_agent_reveal(self):
        self.save("new-cli", calls=25, median_ms=80, p95_ms=600)
        chat = json.loads((self.root / "chat-new.json").read_bytes())
        chat["agent"]["agent_raw_value_absent"] = 19
        self.save("chat-new", **chat)
        results = evaluate(self.root, v7=True)
        self.assertEqual({k for k, v in results.items() if not v}, {"cli_speed", "agent_replies"})

    def test_v7_checks_completion_and_unlabelled_masking_per_dataset(self):
        for processed, hidden, failures in (
            (475, 5, set()),
            (474, 5, {"nv_completion"}),
            (1, 5, {"nv_completion"}),
            (475, 6, {"nv_unlabelled_masking"}),
            (475, -1, {"nv_unlabelled_masking"}),
            (475, None, {"nv_unlabelled_masking"}),
        ):
            with self.subTest(processed=processed, hidden=hidden):
                totals = dict(full=1, processed_rows=processed, exact_echo=processed,
                              held_rows=500 - processed, other_chars=100)
                if hidden is not None:
                    totals["other_chars_hidden"] = hidden
                for stage in ("base", "new"):
                    self.save(f"{stage}-nv", page_sha256=["nv"], by_label={"password": {"full": 1}},
                              totals=totals)
                results = evaluate(self.root, v7=True)
                self.assertEqual({k for k, v in results.items() if not v}, failures)
                self.assertTrue(all(evaluate(self.root).values()))

    def test_v7_matches_optional_candidate_commits_to_regression(self):
        commit = self.run_report["tested_commit"]
        self.assertNotIn("candidate_commit", evaluate(self.root, v7=True))
        cli = dict(calls=25, median_ms=90, p95_ms=100, candidate_commit=commit)
        self.save("new-cli", **cli)
        timing = json.loads((self.root / "new-time.json").read_bytes())
        self.save("new-time", **timing, candidate_commit=commit)
        self.assertTrue(evaluate(self.root, v7=True)["candidate_commit"])
        for mismatch in ("a" * 40, None, 42, "invalid"):
            self.save("new-cli", **(cli | {"candidate_commit": mismatch}))
            self.assertFalse(evaluate(self.root, v7=True)["candidate_commit"])
        self.assertNotIn("candidate_commit", evaluate(self.root))
