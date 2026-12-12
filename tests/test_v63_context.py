from kavach_prerouter.context_detector import verify_phrases


def test_uncertain_word_can_recover_full_phrase():
    text = "🔎 Advertising sales agent."
    assert list(verify_phrases(text, {text.index("sales"): -120})) == [(2, len(text)-1)]
    assert not list(verify_phrases(text, {}))
    assert not list(verify_phrases(text, {0: 0}))


def test_single_word_needs_stronger_evidence_and_exact_boundaries():
    assert not list(verify_phrases("Agnostic", {0: -120}))
    assert list(verify_phrases("Agnostic", {0: -10})) == [(0, 8)]
    assert not list(verify_phrases("Agnosticism", {0: -10}))
