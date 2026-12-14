"""Run local gateway regressions on three parallel CI shards and print aggregate JSON."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ("KAVACH_TEST_NER_DIR", "KAVACH_TEST_COMPACT_DIR", "KAVACH_TEST_GLINER_DIR",
          "KAVACH_NATIVE_LIB", "KAVACH_TEST_HAPROXY_ROOT", "KAVACH_TEST_CODEX_EXECUTABLE",
          "KAVACH_TEST_OCR_TESSDATA")
SMOKE = ("tests/test_context_privacy.py", "tests/test_egress_guard.py",
         "tests/test_v63_credentials.py", "tests/test_v7_runner.py",
         "tests/test_v7_client.py", "tests/test_v7_credentials.py", "tests/test_v7_egress.py",
         "tests/test_v7_reply.py", "tests/test_v7_attributes.py", "tests/test_v7_speed.py",
         "tests/test_v7_gate.py", "tests/test_v7_duration.py", "tests/test_v7_secrets.py",
         "tests/test_v8_access.py", "tests/test_v8_accounts.py", "tests/test_v8_context.py",
         "tests/test_v8_review_coverage.py", "tests/test_v8_declarations.py", "tests/test_v8_table.py",
         "tests/test_v8_local_aliases.py", "tests/test_v8_history.py", "tests/test_v8_fields.py")


# Loaded only in pytest children. Capture the collection before pytest_shards
# applies its trylast partition. Never put node IDs or pytest output in evidence.
def pytest_collection_modifyitems(config, items):
    names = sorted(item.nodeid for item in items)
    config.kavach_collection = (len(names), hashlib.sha256(json.dumps(names).encode()).hexdigest())


def pytest_sessionfinish(session):
    config = session.config
    stats = config.pluginmanager.get_plugin("terminalreporter").stats
    count, digest = getattr(config, "kavach_collection", (0, None))
    issues = [r for group in stats.values() for r in group
              if getattr(r, "skipped", False) or getattr(r, "failed", False)]
    modules = {r.nodeid.split("::", 1)[0] for r in issues}
    report = dict(collected=count, collection_sha256=digest, selected=session.testscollected,
                  passed=len(stats.get("passed", ())), failed=session.testsfailed,
                  skipped=sum(r.skipped for r in issues),
                  problem_modules=sorted(m for m in modules if re.fullmatch(r"tests/test_\w+\.py", m)))
    Path(os.environ["KAVACH_REPORT"]).write_text(json.dumps(report))


def environment(home):
    return {**{name: os.environ[name] for name in ("PATH", "LANG", "LC_ALL", *ASSETS) if name in os.environ},
            "HOME": str(home), "TMPDIR": str(home), "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            "PYTHONNOUSERSITE": "1"}


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, stderr=subprocess.DEVNULL,
                                   env={"PATH": os.environ["PATH"]})


def revision():
    head = git("rev-parse", "HEAD").decode().strip()
    return head, bool(git("status", "--porcelain", "--untracked-files=normal"))


def run_shard(source, home, index, paths):
    home.mkdir(mode=0o700)
    report = home / "counts.json"
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "evaluation.pytest_shards",
           "-p", "evaluation.check_v7", "--kavach-test-shard", f"{index}/3", *paths]
    try:
        result = subprocess.run(cmd, cwd=source, env={**environment(home), "KAVACH_REPORT": str(report)},
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=900)
    except subprocess.TimeoutExpired:
        return dict(shard=index, exit_code=124)
    counts = json.loads(report.read_text()) if report.is_file() else {}
    return dict(shard=index, exit_code=result.returncode, **counts)


def complete(shards):
    if [s["shard"] for s in shards] != [1, 2, 3]:
        return False
    total = sum(s.get("passed", 0) for s in shards)
    return all(s["exit_code"] == 0 and s.get("selected", 0) > 0
               and s["selected"] == s["passed"] and not s["skipped"] and not s["failed"]
               and s["collection_sha256"] == shards[0]["collection_sha256"]
               and s["collected"] == total for s in shards)


def verify(smoke):
    started = monotonic()
    head, dirty = (None, None) if smoke else revision()
    if dirty:
        return dict(ok=False, reason="dirty_checkout")
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        source = ROOT
        if not smoke:
            source = root / "source"
            data = git("archive", head)
            with tarfile.open(fileobj=io.BytesIO(data)) as archive:
                archive.extractall(source, filter="data")
        paths = SMOKE if smoke else ()
        with ThreadPoolExecutor(max_workers=3) as pool:
            jobs = [pool.submit(run_shard, source, root / str(i), i, paths) for i in (1, 2, 3)]
            shards = [job.result() for job in jobs]
    stable = None if smoke else revision() == (head, dirty)
    return dict(ok=(smoke or stable) and complete(shards), mode="smoke" if smoke else "regression",
                tested_commit=head, checkout_stable=stable, shards=shards,
                seconds=round(monotonic() - started, 2),
                **{key: sum(s.get(key, 0) for s in shards) for key in ("passed", "failed", "skipped")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="Exercise a fast subset in the current working tree.")
    try:
        result = verify(parser.parse_args().smoke)
    except (OSError, subprocess.CalledProcessError, tarfile.TarError):
        result = dict(ok=False, reason="snapshot_or_execution_failed")
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["ok"] else 1)
