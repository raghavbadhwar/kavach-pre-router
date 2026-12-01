"""Install a verified bundle and exercise its real CPU model without a network."""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from evaluation.qualification.egress import network_scope
from evaluation.qualification.model import DEFAULT_VARIANT, MODEL_NAME, asset_records, real_model
from evaluation.qualification.pack import verify_tree
from evaluation.qualification.sbom import SBOM


def install(bundle, venv, public_key, fingerprint):
    if sys.version_info[:2] != (3, 12):
        raise ValueError("The bundled wheels require CPython 3.12")
    if venv.exists() or venv.resolve().is_relative_to(bundle.resolve()):
        raise ValueError("Use a new virtual environment path outside the verified bundle")
    manifest = verify_tree(bundle, public_key, fingerprint)
    subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
    python = str(venv.resolve() / "bin" / "python")
    pip = [python, "-m", "pip", "--isolated", "--disable-pip-version-check", "--no-cache-dir"]
    subprocess.run([
        *pip, "install", "--no-index", "--only-binary=:all:", "--require-hashes",
        "--find-links", str(bundle / "wheelhouse"), "-r", str(bundle / "source/requirements.lock"),
    ], check=True)
    subprocess.run([*pip, "check"], check=True)
    receipt = {"candidate_commit": manifest["candidate_commit"], "verified_artifacts": len(manifest["artifacts"]),
               "wheel_count": len(list((bundle / "wheelhouse").glob("*.whl"))), "pip_check": "passed"}
    if manifest["schema_version"] == 2:
        receipt["sbom_sha256"] = next(entry["sha256"] for entry in manifest["artifacts"] if entry["path"] == SBOM)
    return receipt


def model_smoke(assets, state, *, variant=DEFAULT_VARIANT, threads=2):
    import httpx

    cases = [
        ("banking", "Return currency and remaining_income. Subtract existing_payment and proposed_payment "
                    "from monthly_income.",
         {"currency": "INR", "monthly_income": 100, "existing_payment": 20, "proposed_payment": 10},
         {"currency": "INR", "remaining_income": 70}),
        ("legal", "Return the number of elapsed calendar days between current_date and deadline "
                  "as days_until_deadline.",
         {"current_date": "2026-12-01", "deadline": "2026-12-04"}, {"days_until_deadline": 3}),
        ("personal", "Return appointment_date and end_time. Add duration_minutes to start_time and use HH:MM.",
         {"appointment_date": "2026-12-06", "start_time": "09:00", "duration_minutes": 30},
         {"appointment_date": "2026-12-06", "end_time": "09:30"}),
    ]
    results = []
    records = asset_records(variant)
    with real_model(assets, state, variant=variant, slots=1, threads=threads) as provider, \
            httpx.Client(trust_env=False, timeout=90) as client:
        for domain, instruction, facts, expected in cases:
            start = time.monotonic_ns()
            response = client.post(provider.url + "/v1/chat/completions", json={
                "model": MODEL_NAME, "temperature": 0, "max_tokens": 64,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": "Reply with only a JSON object. " + instruction},
                    {"role": "user", "content": json.dumps(facts, separators=(",", ":"))},
                ],
            })
            elapsed_ms = (time.monotonic_ns() - start) / 1_000_000
            response.raise_for_status()
            completion = response.json()
            content = completion["choices"][0]["message"]["content"]
            try:
                answer = json.loads(content)
            except ValueError:
                answer = None
            results.append({
                "domain": domain, "expected": expected, "model_output": content,
                "correct": isinstance(answer, dict) and all(answer.get(key) == value for key, value in expected.items()),
                "system_fingerprint": completion.get("system_fingerprint"), "usage": completion.get("usage"),
                "elapsed_http_ms": elapsed_ms,
            })
        peak_kib = next(int(row.split()[1]) for row in Path(f"/proc/{provider.runtime_pid}/status").read_text().splitlines()
                        if row.startswith("VmHWM:"))
    return {"model": MODEL_NAME, "model_variant": variant, "model_threads": threads,
            "artifact_sha256": records["files"][records["model"]["artifact"]]["sha256"],
            "model_peak_rss_kib": peak_kib, "synthetic_tasks": results,
            "correct": sum(row["correct"] for row in results), "attempted": len(results)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    installation = commands.add_parser("install")
    installation.add_argument("--bundle", type=Path, required=True)
    installation.add_argument("--venv", type=Path, required=True)
    installation.add_argument("--public-key", type=Path, required=True)
    installation.add_argument("--public-key-sha256", required=True)
    model = commands.add_parser("model-smoke")
    model.add_argument("--asset-dir", type=Path, required=True)
    model.add_argument("--model-variant", default=DEFAULT_VARIANT)
    model.add_argument("--threads", type=int, default=2)
    model.add_argument("--output", type=Path)
    args = parser.parse_args()
    network_scope()
    if args.action == "install":
        evidence = install(args.bundle, args.venv, args.public_key, args.public_key_sha256)
    else:
        with TemporaryDirectory(prefix="kavach-real-model-smoke-") as work:
            evidence = model_smoke(args.asset_dir, Path(work), variant=args.model_variant, threads=args.threads)
    report = json.dumps(evidence, indent=2) + "\n"
    if getattr(args, "output", None) is None:
        print(report, end="")
    else:
        args.output.write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
