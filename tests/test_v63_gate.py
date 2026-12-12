import json

import pytest

from evaluation.accuracy_sprint import evaluate


def test_sprint_requires_all_independent_checks(tmp_path):
    def save(name, **report):
        (tmp_path / f"{name}.json").write_text(json.dumps(report))

    for stage in ("base", "new"):
        for dataset in ("nv", "ai", "fresh-nv", "fresh-ai"):
            name = dataset.replace("fresh-", f"fresh-{stage}-") if "-" in dataset else f"{stage}-{dataset}"
            save(name, page_sha256=[dataset], by_label={"password": {"full": 5}},
                 totals=dict(processed_rows=500, exact_echo=495, full=495, missed=5))
        save(f"{stage}-credentials", fixture_sha256="fixed", totals=dict(private=120, full=120))
    for stage in ("blind", "alternate"):
        save(stage, fixture_sha256="other", totals=dict(private=120, full=120))
    times = {name: dict(pairs=300, exact=300, p95_ms=29) for name in ("contact", "task", "memo")}
    save("new-time", **times)
    assert all(evaluate(tmp_path).values())
    times["task"]["p95_ms"] = 30
    save("new-time", **times)
    save("new-ai", page_sha256=["ai"], by_label={"PIN": {"partial": 1}},
         totals=dict(processed_rows=500, exact_echo=494, full=494, missed=6))
    save("new-credentials", fixture_sha256="fixed", totals=dict(private=120, full=119))
    assert {key for key, ok in evaluate(tmp_path).items() if not ok} == {
        "ai_coverage", "ai_echo", "ai_credentials", "credentials", "task",
    }
    save("new-credentials", fixture_sha256="changed")
    with pytest.raises(ValueError):
        evaluate(tmp_path)
