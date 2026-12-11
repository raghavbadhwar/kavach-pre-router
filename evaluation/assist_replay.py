"""Replay public English examples or check a freshly provisioned local assistant."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from evaluation.harness import ROOT, gateway, service, unused_port
from evaluation.industry_capture import capture_provider, grade_case, observe, validate_cases
from kavach_prerouter.revocations import Revocations
from kavach_prerouter.security import TOKEN, Scope, issue_token


def public_examples(work):
    cases = validate_cases([case for path in sorted((ROOT / "evaluation").glob("industry*public_cases.json"))
                            for case in json.loads(path.read_text()) if case["language"] == "en"])
    policy = work / "policy.json"
    policy.write_text(json.dumps({"schema_version": 1, "applications": ["desk"], "local_model": "kavach-echo"}))
    policy.chmod(0o600)
    ledger = Revocations.initialize(work / "ledger.sqlite")
    env = {"KAVACH_PROFILE": "high-assurance", "KAVACH_REVOCATION_DB": str(ledger.path),
           "KAVACH_ASSIST_POLICY_FILE": str(policy)}
    totals = Counter()
    failed = []
    try:
        with capture_provider(None) as local, gateway(work, local, extra_env=env) as (url, key, _):
            scope = Scope("demo", "case", "session", domain="privacy", task="assist", actor="human",
                          application="desk", capabilities=frozenset({"submit", "reveal"}))
            auth = issue_token(key, scope, revocations=ledger)
            for case in cases:
                before = len(local.attempts)
                status, echo, code = observe(url, auth, case["text"], model="kavach-private")
                attempts = local.attempts[before:]
                row = grade_case(case, status, echo, attempts, code)
                totals.update(row["metrics"])
                if not row["passed"]:
                    failed.append(case["id"])
                    for attempt in attempts:
                        # Only committed fictional fixtures, with opaque IDs removed.
                        sent = json.loads(attempt["body_utf8"])["messages"][-1]["content"]
                        print(case["id"], TOKEN.sub("<MASK>", sent))
    finally:
        ledger.close()
    print(json.dumps({"cases": len(cases), "failed": failed, "metrics": totals}, indent=2))
    return not failed


def managed(work, directory):
    if not (directory / "managed").is_file():
        raise SystemExit("Expected a managed local installation.")
    launcher = directory.resolve() / "kavach"
    port = unused_port()
    url = f"http://127.0.0.1:{port}"
    marker = "avery.fixture@example.invalid"
    prompt = "Repeat this contact exactly: " + marker
    log = work / "gateway.log"

    def invoke(command, data):
        return subprocess.run([launcher, command, "--gateway", url], input=data, text=True, cwd=work,
                              capture_output=True, timeout=115, check=True).stdout

    with service([launcher, "serve", "--port", str(port)], work, os.environ.copy(), url, "/readyz", log):
        human = invoke("ask", prompt)
        calls = [
            {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"method": "notifications/initialized"},
            {"id": 2, "method": "tools/list"},
            {"id": 3, "method": "tools/call", "params": {"name": "kavach_ask", "arguments": {"prompt": prompt}}},
        ]
        raw = invoke("mcp", "".join(json.dumps({"jsonrpc": "2.0", **call}) + "\n" for call in calls))
        replies = [json.loads(line) for line in raw.splitlines()]
    checks = {
        "cli_restored": marker in human,
        "mcp_masked": marker not in raw and [r["id"] for r in replies] == [1, 2, 3]
                      and all("result" in r for r in replies)
                      and bool(TOKEN.search(replies[-1]["result"]["content"][0]["text"])),
        "log_clean": marker not in log.read_text(),
    }
    print(json.dumps(checks))
    return all(checks.values())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--managed-dir", type=Path, help="Dedicated test installation with fresh local credentials.")
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        passed = managed(Path(temp), args.managed_dir) if args.managed_dir else public_examples(Path(temp))
    raise SystemExit(0 if passed else 1)
