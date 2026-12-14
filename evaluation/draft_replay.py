"""Replay the installed CLI with a pinned local model and fictional private batches."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from evaluation.harness import ROOT, service, unused_port
from evaluation.qualification.model import MODEL_NAME, real_model
from kavach_prerouter.codex_privacy import PROMPT_INSTRUCTIONS
from kavach_prerouter.drafts import public_instruction


def batch(kind):
    return [{"recipient": f"Fixture {kind} {n}", "facts": {"Office": f"Suite {n}"},
             "change": {"before": "80000", "after": "100000", "currency": "INR"}} for n in range(100)]


def evaluate(launcher, gateway, env, model, state, kind):
    def requests():
        return [r for r in model.requests if r["path"] == "/v1/chat/completions"]

    rows = batch(kind)
    template = state / f"{kind}.txt"

    def draft(*args, data=None):
        result = subprocess.run([launcher, "draft", kind, "--gateway", gateway, *args], env=env, cwd=ROOT,
                                text=True, capture_output=True, input=data if data is not None else json.dumps(rows), timeout=90)
        if result.returncode:
            raise RuntimeError(f"{kind} failed (exit {result.returncode})")
        return result.stdout

    first = len(requests())
    start = perf_counter()
    rendered = json.loads(draft("--use-assistant"))
    elapsed = perf_counter() - start
    calls = requests()[first:]
    expected = [{"role": "system", "content": PROMPT_INSTRUCTIONS},
                {"role": "user", "content": public_instruction(kind)}]
    if len(calls) != 1 or json.loads(calls[0]["body"]) != {"model": MODEL_NAME, "messages": expected, "stream": False}:
        raise ValueError("Expected exactly one fixed public provider request")
    # The complete content must match except the two public sentences.
    lines = rendered[0].splitlines()
    opening, closing = lines[2], lines[-1]
    for row, output in zip(rows, rendered, strict=True):
        reference = (f"Dear {row['recipient']},\n\n{opening}\n\nOffice: {row['facts']['Office']}\n"
                     "Previous amount: INR 80,000.00\nNew amount: INR 100,000.00\n"
                     f"Change: INR +20,000.00 (+25.00%)\n\n{closing}")
        if output != reference:
            raise ValueError("Unexpected private record or computation")
    template.write_text(f"{opening}\n[details]\n{closing}\n")
    start = perf_counter()
    reused = json.loads(draft("--template", template))
    offline = perf_counter() - start
    table = "recipient,Office,before,currency,after\n" + "".join(
        f"{row['recipient']},{row['facts']['Office']},80000,INR,100000\n" for row in rows)
    csv_rendered = json.loads(draft("--template", template, "--csv", data=table))
    if reused != rendered or csv_rendered != rendered or len(requests()) != first + 1:
        raise ValueError("Offline reuse must be identical and must not call the model")
    return dict(kind=kind, records=len(rows), public_only=True, model_requests=1, correct=len(rows),
                identical_reuse=True, csv_identical=True, reuse_calls=0, first_ms=round(1000*elapsed), reuse_ms=round(1000*offline))


def run(root, assets, compact, gliner=None):
    args = [ROOT / "setup-kavach.sh", "--data-dir", root, "--no-install", "--ner-assets", compact]
    if gliner:
        args += ["--gliner-assets", gliner]
    env = dict(os.environ, KAVACH_VENV=str(Path(sys.executable).parent.parent))
    subprocess.run(args, env=env, cwd=ROOT, capture_output=True, check=True, timeout=60)
    env.pop("KAVACH_VENV")
    launcher = root / "kavach"
    path = root / "policy.json"
    policy = json.loads(path.read_bytes())
    policy.update(local_model=MODEL_NAME, ner_profile="compact")
    path.write_text(json.dumps(policy))
    with real_model(assets, root, slots=1, threads=2) as model:
        port = unused_port()
        gateway = f"http://127.0.0.1:{port}"
        env["KAVACH_LOCAL_URL"] = model.url
        with service([launcher, "serve", "--port", str(port)], ROOT, env, gateway, "/readyz", root / "log"):
            return [evaluate(launcher, gateway, env, model, root, k) for k in ("update", "reminder", "confirmation")]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--compact", type=Path, required=True)
    parser.add_argument("--gliner", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        results = run(Path(directory), args.model, args.compact, args.gliner)
    print(json.dumps(dict(provider="pinned local", profile="hybrid" if args.gliner else "compact",
                          results=results), indent=2))
