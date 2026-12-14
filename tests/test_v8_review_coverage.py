from collections import Counter
import json
from types import SimpleNamespace

import pytest

from evaluation.review_coverage import counts, targets, validate
from kavach_prerouter.errors import GatewayError


def sample(text="fiction"):
    return dict(truncated_cells=[], row=dict(source_text=text, language="en", privacy_mask=[
        dict(start=0, end=len(text), value=text, label="PASSWORD")]))


def test_bad_pages_cannot_improve_scores():
    seen = set()
    validate([sample()], seen)
    with pytest.raises(ValueError):
        validate([sample()], seen)
    for invalid in ([], [dict(sample(), truncated_cells=["label"])]):
        with pytest.raises(ValueError):
            validate(invalid, set())
    for edit in (dict(start=1), dict(end=8), dict(value="other"), dict(label="invalid\n")):
        data = sample()
        data["row"]["privacy_mask"][0].update(edit)
        with pytest.raises(ValueError):
            validate([data], set())


class Fixture:
    def __init__(self):
        self.vault = SimpleNamespace(restore=lambda *args, **kwargs: self.text)

    def hold(self, owner, queue, version, model, text):
        self.text = text
        if text == "hold":
            raise GatewayError(422, "unverified_protected_value")
        self.vault.hidden = set(range(len(text) - int(text == "partial")))
        return queue.hold(owner, operation=dict(masked_prompt="masked", task_id="unit"))

    def proposal(self, reviewer, op):
        if self.text == "stop":
            raise GatewayError(422, "egress_privacy_hold")
        message = dict(content="other" if self.text == "changed" else op["masked_prompt"])
        return SimpleNamespace(content=json.dumps(dict(messages=[message])).encode())


def test_partial_and_held_records_are_distinct_from_success():
    rows = [sample(s) for s in ("fiction", "partial", "hold", "stop")]
    report = counts(rows, Fixture(), None, None)
    t = report["totals"]
    assert t["inputs"] == 4 and t["previews"] == 2 and t["complete"] == 1
    assert t["source_holds"] == t["guard_holds"] == t["credential_gaps"] == 1
    assert t["partial"] == 1 and t["exact_restore"] == 2 and t["held_labels"] == 2
    assert "fiction" not in json.dumps(report)
    assert not targets(t)["documents"] and not targets(t)["credentials"]
    with pytest.raises(ValueError):
        counts([sample("changed")], Fixture(), None, None)


def test_one_failed_span_per_document_can_hide_behind_high_recall():
    t = Counter(inputs=100, previews=100, complete=0, full=9900, missed=100,
                credentials=100, other_chars=100, other_chars_hidden=5, exact_restore=100)
    assert targets(t)["coverage"] and not targets(t)["documents"]
    t["complete"] = 99
    assert all(targets(t).values())
    t["other_chars_hidden"] = 6
    assert not targets(t)["utility_proxy"]


def test_matched_denominators_separate_coverage_changes_from_holds():
    from evaluation.compare_previews import compare

    example = dict(sha256="b" * 64, outcomes=["F", "MP", "H", "F"],
                   totals=dict(inputs=4, previews=3, complete=2, full=2, missed=1, partial=1, held_labels=1, guard_holds=1))
    changed = dict(example, outcomes=["H", "FF", "F", "M"],
                   totals=dict(inputs=4, previews=3, complete=2, full=3, missed=1, held_labels=1, source_holds=1))
    old = dict(profile="compact", pages=[example])
    new = dict(profile="compact", pages=[changed])
    result = compare(old, new)["totals"]
    assert result["paired_previews"] == 2 and result["paired_labels"] == 3
    assert result["newly_available"] == result["newly_held"] == 1
    assert result["gained_clean"] == result["lost_clean"] == 2
    assert result["before_full"] == 1 and result["after_full"] == 2
    assert result["newly_protected"] == 2 and result["no_longer_full"] == 1
    for bad in [dict(new, profile="hybrid"), dict(new, pages=[dict(changed, sha256="c" * 64)]),
                dict(new, pages=[]), dict(new, pages=[dict(changed, totals=dict(changed["totals"], source_holds=0))]),
                dict(new, pages=[dict(changed, outcomes=["H", "F", "F", "M"])])]:
        with pytest.raises(ValueError):
            compare(old, bad)
    with pytest.raises(ValueError, match="Reused page"):
        compare(dict(old, pages=[example]*2), dict(new, pages=[changed]*2))


def test_declarations_are_only_included_in_explicit_diagnostic():
    class Declared(Fixture):
        def hold(self, *args, sensitive_values):
            if sensitive_values == ["unsupported"]:
                raise GatewayError(400, "invalid_sensitive_values")
            assert sensitive_values == ["customer"]
            return super().hold(*args)

    rows = [sample("customer"), sample("unsupported")]
    result = counts(rows, Declared(), None, None, declared=True)
    assert result["outcomes"] == ["F", "H"]
    assert result["totals"]["unsupported_declarations"] == result["totals"]["source_holds"] == 1
    assert "customer" not in json.dumps(result)


def test_final_requires_correct_pages_and_each_individual_target():
    from copy import deepcopy
    from evaluation.compare_previews import final_comparison
    from evaluation.v8_pages import MANIFEST

    ids = json.loads(MANIFEST.read_bytes())
    totals = Counter(inputs=500, full=500, complete=500, exact_restore=500, credentials=500,
                     previews=500, other_chars=1000)
    old = dict(profile="compact", pages=[
        dict(sha256=ids[f"test{group}-{page}"], outcomes=["F"] * 500, totals=dict(totals),
             by_label={"password": {"full": 500}}, targets=targets(totals))
        for group in (1, 2) for page in ("ai", "nv")])
    assert final_comparison(old, old)["passed"]
    with pytest.raises(ValueError, match="final pages"):
        final_comparison(old, old, confirmation=True)
    reserve = dict(old, pages=[dict(old["pages"][0], sha256=ids[f"reserve{i}-{source}"])
                               for i in range(1, 5) for source in ("ai", "nv")])
    assert final_comparison(reserve, reserve, confirmation=True)["passed"]
    audit = dict(old, pages=[dict(old["pages"][0], sha256=ids[f"audit{i}-{source}"])
                             for i in (1, 2) for source in ("ai", "nv")])
    assert final_comparison(audit, audit, audit=True)["passed"]
    with pytest.raises(ValueError, match="final pages"):
        final_comparison(old, old, audit=True)
    with pytest.raises(ValueError, match="final pages"):
        final_comparison(reserve, reserve)
    changed = deepcopy(old)
    changed["pages"][1]["totals"]["other_chars_hidden"] = 51
    with pytest.raises(ValueError, match="thresholds"):
        final_comparison(old, changed)
    changed["pages"][1]["targets"]["utility_proxy"] = False
    assert not final_comparison(old, changed)["passed"]
    changed["pages"][1]["by_label"]["password"]["full"] = 1
    with pytest.raises(ValueError, match="category report"):
        final_comparison(old, changed)
    with pytest.raises(ValueError, match="final pages"):
        final_comparison(old, dict(old, pages=old["pages"][:-1]))
