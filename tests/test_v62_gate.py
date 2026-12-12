import pytest

from evaluation.coverage_gate import compare


def report(full, partial, **extra):
    return dict(page_sha256=["fixture"], totals=dict(full=full, partial=partial, **extra))


def test_gate_does_not_round_up_or_count_partial_spans():
    assert compare(report(80, 20), report(99, 1))["passed"]
    result = compare(report(80, 19), report(98, 1))
    assert not result["passed"] and result["shortfall"] == 1


def test_gate_rejects_empty_or_unpaired_evidence():
    for candidate in (report(0, 0), report(99, 0), report(100, 0, held_rows=1),
                      dict(report(100, 0), page_sha256=["other"])):
        with pytest.raises(ValueError):
            compare(report(90, 10), candidate)
    with pytest.raises(ValueError):
        compare(report(0, 0), report(0, 0))
