import io
import json
import tarfile
from types import SimpleNamespace

import pytest

from evaluation import check_v7 as runner


def good_shards():
    return [dict(shard=i, exit_code=0, passed=4, selected=4, failed=0, skipped=0,
                 collection_sha256="fixture", collected=12) for i in (1, 2, 3)]


@pytest.mark.parametrize("change", [
    {"skipped": 1}, {"exit_code": 5}, {"failed": 1}, {"collection_sha256": "other"},
    {"selected": 3}, {"passed": 3}, {"shard": 1}, {"collected": 13},
])
def test_missing_or_inconsistent_results_are_rejected(change):
    reports = good_shards()
    assert runner.complete(reports)
    assert not runner.complete(reports[1:])
    reports[1].update(change)
    assert not runner.complete(reports)


def test_child_environment_is_allowlisted(monkeypatch, tmp_path):
    for key in ("openrouter_api_key", "ACCOUNT_SECRET", "OPENAI_API_KEY", "PYTEST_ADDOPTS", "PYTHONPATH"):
        monkeypatch.setenv(key, "must-not-leak")
    monkeypatch.setenv("KAVACH_TEST_COMPACT_DIR", "/fixture")
    env = runner.environment(tmp_path)
    assert "must-not-leak" not in str(env)
    assert env["HOME"] == str(tmp_path)
    assert env["KAVACH_TEST_COMPACT_DIR"] == "/fixture"


def test_dirty_or_moving_source_cannot_be_release_evidence(monkeypatch):
    monkeypatch.setattr(runner, "revision", lambda: ("first", True))
    assert not runner.verify(False)["ok"]
    states = iter([("first", False), ("second", False)])
    monkeypatch.setattr(runner, "revision", lambda: next(states))
    snapshot = io.BytesIO()
    with tarfile.open(fileobj=snapshot, mode="w"):
        pass
    monkeypatch.setattr(runner, "git", lambda *args: snapshot.getvalue())
    monkeypatch.setattr(runner, "run_shard", lambda source, home, i, paths: good_shards()[i - 1])
    assert not runner.verify(False)["ok"]
    assert runner.verify(True)["ok"]


def test_report_excludes_parameters_and_failure_output(monkeypatch, tmp_path):
    path = tmp_path / "results.json"
    monkeypatch.setenv("KAVACH_REPORT", str(path))
    skipped = SimpleNamespace(nodeid="tests/test_demo.py::test_name[private]", skipped=True)
    failed = SimpleNamespace(nodeid="tests/test_demo.py::test_name[other]", skipped=False,
                             failed=True, longrepr="sensitive")
    reporter = SimpleNamespace(stats={"skipped": [skipped], "failed": [failed]})
    config = SimpleNamespace(pluginmanager=SimpleNamespace(get_plugin=lambda name: reporter))
    runner.pytest_sessionfinish(SimpleNamespace(config=config, testscollected=2, testsfailed=1))
    report = json.loads(path.read_text())
    assert report["problem_modules"] == ["tests/test_demo.py"]
    assert report["skipped"] == report["failed"] == 1
    assert "private" not in str(report) and "sensitive" not in str(report)
