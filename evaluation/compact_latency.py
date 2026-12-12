"""Measure warm compact-profile HTTP overhead against a loopback echo provider."""

import argparse
import json
import os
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


def measure(client, gateway, local, token, source, count):
    path = "/v1/chat/completions"
    payload = {"model": MODEL, "messages": [message(source)]}
    headers = {"Authorization": "Bearer " + token}

    def via():
        start = perf_counter_ns()
        response = client.post(gateway + path, headers=headers, json=payload)
        elapsed = perf_counter_ns() - start
        response.raise_for_status()
        wire = local.requests[-1]["body"]
        if EMAIL.encode() in wire or not TOKEN.search(wire.decode()):
            raise RuntimeError("Expected synthetic email to be masked")
        return elapsed, response.json()["choices"][0]["message"]["content"] == source, wire

    def direct(wire):
        start = perf_counter_ns()
        response = client.post(local.url + path, content=wire, headers={"Content-Type": "application/json"})
        elapsed = perf_counter_ns() - start
        response.raise_for_status()
        if not TOKEN.search(response.json()["choices"][0]["message"]["content"]):
            raise RuntimeError("Expected masked loopback echo")
        return elapsed

    _, _, wire = via()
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


def benchmark(assets, count):
    with (patch.dict(os.environ, KAVACH_ASSIST_NER_DIR=str(assets.resolve())),
          TemporaryDirectory() as temp, assist(Path(temp), ner_profile="compact") as (url, key, ledger, local),
          httpx.Client(trust_env=False, timeout=15) as client):
        token = credential(key, ledger, reveal=True)
        return {name: measure(client, url, local, token, source, count) for name, source in CASES.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assets", type=Path)
    parser.add_argument("--pairs", type=int, default=100)
    args = parser.parse_args()
    if args.pairs < 20:
        parser.error("Use at least 20 pairs for a p95.")
    print(json.dumps(benchmark(args.assets, args.pairs), indent=2))
