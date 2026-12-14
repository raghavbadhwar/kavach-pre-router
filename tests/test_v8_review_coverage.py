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
