from kavach_prerouter._identifier_weights import TREE
from kavach_prerouter.identifier_model import spans


def test_identifier_tree_is_bounded_and_acyclic():
    for i, (feature, threshold, left, right) in enumerate(TREE):
        assert 0 <= feature < 14 and threshold >= 0
        for child in (left, right):
            assert child in (-1, -2) or i < child < len(TREE)


def test_identifier_offsets_and_neutral_quantities():
    text = "Å · Patient MRN: AXZ98435. Please review 354 items. 100% of 1000 units."
    assert [text[a:b] for a, b in spans(text)] == ["AXZ98435"]
    assert not list(spans("Claim queue code: HIX-Q8ML-K6A. Contents due in 15 days."))
