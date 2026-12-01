"""Replay public release gates from clean checkouts and checkpoint their evidence."""

import argparse
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
from tempfile import NamedTemporaryFile

from evaluation.capture_environment import capture, sha256
from evaluation.qualification.deployment import launch_arguments, selected
from evaluation.qualification.model import verify_assets

BASELINE = "20cda8f979d8c93cfa42552ccd51187bd6ba2fb4"


def revision(root):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root, text=True).strip()

    if git("status", "--porcelain", "--untracked-files=normal"):
        raise ValueError(f"Use a clean checkout for {root}")
    return git("rev-parse", "--verify", "HEAD")


def save(path, data):
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8") as tmp:
        json.dump(data, tmp, indent=2, ensure_ascii=False)
        tmp.write("\n")
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, path)


def replay(args):
    gateway, benchmark, workbench, out = args.gateway, args.baseline, args.workbench, args.output
    if any(out.is_relative_to(root) for root in (gateway, benchmark, workbench)):
        raise ValueError("Keep generated evidence outside all three checkouts.")
    commits = {label: revision(root) for label, root in (
        ("gateway", gateway), ("baseline", benchmark), ("workbench", workbench))}
    if commits["baseline"] != BASELINE:
        raise ValueError(f"The historical gateway must be checked out at {BASELINE}.")
    if not (workbench / ".next/BUILD_ID").is_file():
        raise ValueError("Build the checked-out workbench before the disconnected replay.")
    assets = verify_assets(args.assets)
    deployment = selected(args, gateway)
    bundle = {"commits": commits, "runtime": capture(gateway, commits["gateway"]),
              "node_version": subprocess.check_output([args.node, "--version"], text=True).strip(),
              "model_variant": assets["variant"],
              "asset_sha256": {name: item["sha256"] for name, item in assets["files"].items()},
              "workbench_build_id": (workbench / ".next/BUILD_ID").read_text().strip(),
              "runner_sha256": sha256(Path(__file__))}
    if deployment:
        bundle["deployment"] = deployment.evidence()
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (out / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        journal_path = out / "replay.json"
        if journal_path.exists():
            journal = json.loads(journal_path.read_text())
            if journal["inputs"] != bundle:
                raise ValueError("Release inputs changed. Choose a fresh evidence directory.")
        else:
            if any(path.name != ".lock" for path in out.iterdir()):
                raise ValueError("Choose a new evidence directory or an existing replay.")
            journal = {"inputs": bundle, "steps": {}}
            save(journal_path, journal)

        def traced(name, *command):
            return ["-m", "evaluation.qualification.egress", "--phase", name,
                    "--output", str(out / (name + "-egress.json")), "--", *command]

        steps = {
            "maskflow": (["evaluation/maskflow_smoke.py"], []),
            "regression": (["-m", "pytest", "-q", "--junitxml", str(out / "regression.xml")], ["regression.xml"]),
        }
        for phase, command in (
            ("routing", ["-m", "evaluation.qualification.routing", "--output", str(out / "routing.json")]),
            ("workbench", ["-m", "evaluation.demo", "--workbench", str(workbench), "--node", str(args.node),
                           "--capture", str(out / "workbench.json")]),
            ("recovery", ["-m", "pytest", "-q", "tests/test_recovery_integrity.py", "tests/test_restored_tenants.py",
                          "tests/test_restored_expiry.py", "tests/test_qualification_vault.py",
                          "--junitxml", str(out / "recovery.xml")]),
            ("upgrade", ["-m", "evaluation.qualification.upgrade", "--baseline", str(benchmark),
                         "--output", str(out / "upgrade.json")]),
            ("review", ["-m", "evaluation.qualification.review_smoke", "--assets", str(args.assets),
                        "--output", str(out / "review.json")]),
        ):
            result = phase + (".xml" if phase == "recovery" else ".json")
            steps[phase] = traced(phase, *command), [result, phase + "-egress.json"]

        for name, (command, files) in steps.items():
            existing = journal["steps"].get(name)
            if existing and existing["status"] == "passed":
                if all((out / file).is_file() and sha256(out / file) == checksum
                       for file, checksum in existing["files"].items()):
                    continue
                raise ValueError(f"Completed evidence changed for {name}. Choose a fresh output directory.")
            invocation = [str(gateway / "evaluation/disconnected.sh"), *command]
            entry = {"command": shlex.join(invocation), "started": datetime.now(timezone.utc).isoformat(),
                     "status": "running"}
            journal["steps"][name] = entry
            save(journal_path, journal)
            print(f"Running {name}", flush=True)
            log = out / (name + ".log")
            env = {**os.environ, "KAVACH_LAB_PYTHON": sys.executable}
            if deployment:
                env.update(deployment.verifier_environment())
            with log.open("w") as handle:
                result = subprocess.run(invocation, cwd=gateway, stdout=handle, stderr=subprocess.STDOUT,
                                        env=env)
            entry.update(status="failed" if result.returncode else "passed", returncode=result.returncode,
                         finished=datetime.now(timezone.utc).isoformat())
            if not result.returncode:
                entry["files"] = {file: sha256(out / file) for file in [log.name, *files]}
            save(journal_path, journal)
            if result.returncode:
                raise RuntimeError(f"{name} failed. See {log}.")
        if any(revision(root) != commits[label] for label, root in (
                ("gateway", gateway), ("baseline", benchmark), ("workbench", workbench))):
            raise ValueError("A checkout changed during the run.")
        print(journal_path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    launch_arguments(parser)
    parser.add_argument("--gateway", type=Path, default=Path.cwd())
    for flag in ("baseline", "workbench", "assets", "output"):
        parser.add_argument("--" + flag, type=Path, required=True)
    parser.add_argument("--node", type=Path, default=shutil.which("node"), required=not shutil.which("node"))
    args = parser.parse_args()
    for key in ("gateway", "baseline", "workbench", "assets", "output", "node", "deployment_file", "proxy_root"):
        if (value := getattr(args, key)) is not None:
            setattr(args, key, Path(value).resolve())
    try:
        replay(args)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()
