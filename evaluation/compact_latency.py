"""Measure warm compact-profile HTTP overhead against a loopback echo provider."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from unittest.mock import patch

import httpx

from kavach_prerouter.protection import TOKEN
from tests.test_assist_sdk import EMAIL, MODEL, assist, credential, message

CASES = {
    "contact": f"Repeat this contact exactly: {EMAIL}",
    "task": f"Draft a short update for {EMAIL}. The loading bay received 32 boxes and rejected 5 damaged boxes. How many remain?",
    "memo": (f"Send the following summary to {EMAIL}. The morning shift received three shipments. "
             "Two boxes were damaged during unloading. Confirm the replacement schedule with the warehouse "
             "and request a revised packing list. Include the number of items still awaiting inspection."),
}


def measure(client, gateway, local, token, source, count, *, changed=False):
    path = "/v1/chat/completions"
    payload = {"model": MODEL, "messages": [message(source)]}
    headers = {"Authorization": "Bearer " + token}

    expected = source
    local.forced_text = None

    def via():
        start = perf_counter_ns()
        response = client.post(gateway + path, headers=headers, json=payload)
        elapsed = perf_counter_ns() - start
        response.raise_for_status()
        wire = local.requests[-1]["body"]
        if EMAIL.encode() in wire or not TOKEN.search(wire.decode()):
            raise RuntimeError("Expected synthetic email to be masked")
        return elapsed, response.json()["choices"][0]["message"]["content"] == expected, wire

    def direct(wire):
        start = perf_counter_ns()
        response = client.post(local.url + path, content=wire, headers={"Content-Type": "application/json"})
        elapsed = perf_counter_ns() - start
        response.raise_for_status()
        if not TOKEN.search(response.json()["choices"][0]["message"]["content"]):
            raise RuntimeError("Expected masked loopback echo")
        return elapsed

    _, _, wire = via()
    if changed:
        # Issue the token through the real gateway. The simulated provider
        # returns a different sentence containing that same opaque token.
        masked = json.loads(wire)["messages"][-1]["content"]
        local.forced_text = f"Please notify {TOKEN.search(masked)[0]} when the report is ready."
        expected = f"Please notify {EMAIL} when the report is ready."
    samples, exact = [], 0
    for i in range(count + 10):
        if i % 2 == 0:
            baseline = direct(wire)
        elapsed, restored, wire = via()
        if i % 2:
            baseline = direct(wire)
        if i >= 10:
            samples.append((elapsed - baseline) / 1e6)
            exact += int(restored)
    return dict(chars=len(source), pairs=count, exact=exact, median_ms=median(samples),
                p95_ms=sorted(samples)[(95 * count - 1) // 100])


def cli_latency(url, token, local, root, count, *, jsonl=False):
    """Time new CLI processes, including token read, HTTP call and checked answer."""
    token_file = root / "benchmark.token"
    token_file.touch(mode=0o600)
    token_file.write_text(token)
    command = [sys.executable, "-m", "kavach_prerouter.client", "ask",
               "--gateway", url, "--token-file", str(token_file)]
    samples = []
    if jsonl:
        from select import select

        line = json.dumps({"prompt": CASES["contact"]}) + "\n"
        start = perf_counter_ns()
        with subprocess.Popen([*command, "--jsonl"], text=True, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
            try:
                for i in range(count + 1):
                    process.stdin.write(line)
                    process.stdin.flush()
                    if not select([process.stdout], [], [], 15)[0]:
                        raise TimeoutError("CLI produced no answer")
                    reply = json.loads(process.stdout.readline())
                    ms = (perf_counter_ns() - start) / 1e6
                    if reply != {"answer": CASES["contact"]} or EMAIL.encode() in local.requests[-1]["body"]:
                        raise RuntimeError("JSON Lines check failed")
                    if i == 0:
                        first = ms
                    else:
                        samples.append(ms)
                    start = perf_counter_ns()
                process.stdin.close()
                if process.wait(timeout=5) or len(local.requests) != count + 1:
                    raise RuntimeError("Unexpected CLI termination or dispatch count")
            finally:
                if process.poll() is None:
                    process.kill()
        return dict(calls=count, first_ms=first, median_ms=median(samples),
                    p95_ms=sorted(samples)[(95 * count - 1) // 100])
    for _ in range(count):
        start = perf_counter_ns()
        reply = subprocess.run(command, text=True, input=CASES["contact"], capture_output=True,
                               timeout=15, check=True)
        samples.append((perf_counter_ns() - start) / 1e6)
        if reply.stdout.rstrip() != CASES["contact"] or EMAIL.encode() in local.requests[-1]["body"]:
            raise RuntimeError("CLI check failed")
    return dict(calls=count, median_ms=median(samples), p95_ms=sorted(samples)[(95 * count - 1) // 100])


def history_latency(client, url, local, key, ledger, count):
    """One warmup and disjoint eight-turn chats. Include all gateway and HTTP time."""
    samples = [[] for _ in range(8)]
    local.forced_text = "Update recorded."
    for trial in range(count + 1):
        token = credential(key, ledger, reveal=True, actor=f"operator{trial}")
        history = []
        for turn, times in enumerate(samples):
            email = f"case{trial}x{turn}@example.invalid"
            history.append(message(f"Send the latest status to {email}. We have 27 parcels in the loading bay. "
                                   "Record the next collection."))
            start = perf_counter_ns()
            reply = client.post(url + "/v1/chat/completions", headers={"Authorization": "Bearer " + token},
                                json={"messages": history, "model": MODEL})
            elapsed = (perf_counter_ns() - start) / 1e6
            reply.raise_for_status()
            output = reply.json()["choices"][0]["message"]
            body = local.requests[-1]["body"]
            entries = json.loads(body)["messages"]
            if (b"@example.invalid" in body or output["content"] != local.forced_text
                    or len(entries) != 2 * (turn + 1) or any(not TOKEN.search(x["content"]) for x in entries[1::2])):
                raise ValueError("Unexpected history, missing protection or incorrect reply")
            if trial:
                times.append(elapsed)
            history.append(output)
    if len(local.requests) != len(samples) * (count + 1):
        raise ValueError("Unexpected number of history dispatches")
    return [dict(turn=i + 1, calls=len(s), median_ms=median(s), p95_ms=sorted(s)[(95 * len(s) - 1) // 100])
            for i, s in enumerate(samples)]


def benchmark(assets, count, *, changed=False, cli=False, jsonl=False, history=None):
    settings = {"detection_cache_seconds": 30} if history == "reuse" else {}
    with (patch.dict(os.environ, KAVACH_ASSIST_NER_DIR=str(assets.resolve())),
          TemporaryDirectory() as temp, assist(Path(temp), ner_profile="compact", **settings) as (url, key, ledger, local),
          httpx.Client(trust_env=False, timeout=15) as client):
        if history:
            return dict(mode=history, samples=history_latency(client, url, local, key, ledger, count))
        token = credential(key, ledger, reveal=True)
        if cli or jsonl:
            return cli_latency(url, token, local, Path(temp), count, jsonl=jsonl)
        return {name: measure(client, url, local, token, source, count, changed=changed)
                for name, source in CASES.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assets", type=Path)
    parser.add_argument("--pairs", type=int, default=100)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--changed", action="store_true", help="Benchmark a new, non-echo answer.")
    mode.add_argument("--cli", action="store_true", help="Benchmark a fresh CLI process per call.")
    mode.add_argument("--jsonl", action="store_true", help="Benchmark a long-lived text client, with cold start separate.")
    mode.add_argument("--history", choices=["normal", "reuse"], help="Measure complete eight-turn chats.")
    args = parser.parse_args()
    if args.pairs < 20:
        parser.error("Use at least 20 pairs for a p95.")
    print(json.dumps(benchmark(args.assets, args.pairs, changed=args.changed, cli=args.cli,
                               jsonl=args.jsonl, history=args.history), indent=2))
