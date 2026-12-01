from evaluation.privacy_replay import passes_structural_gates, replay


def test_cross_domain_provider_capture():
    result = replay()
    assert {case["domain"] for case in result["cases"]} == {"banking", "legal", "personal"}
    assert result["local_requests"] == len(result["cases"])
    assert all(all(case["coverage"].values()) for case in result["cases"])
    assert passes_structural_gates(result)
