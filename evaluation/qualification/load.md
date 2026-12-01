# Paired socket soak

Run from the candidate checkout with its locked Python 3.12 environment installed. Give each run a new output directory.

```sh
evaluation/disconnected.sh -m evaluation.qualification.load \
  --profile high-assurance --seconds 1800 --output /absolute/path/to/high-assurance-load
```

The harness uses 16 concurrent authenticated clients across four tenants. The clients rotate across synthetic banking, legal and personal tasks with exactly 4,096 bytes per original JSON request. Each one-second round launches a 16-client gateway wave and a 16-client direct wave against the same local responder. Round parity determines which wave runs first. Five warm-up rounds and the separate outage, isolation and overload probes are excluded from latency. The final wave starts at or after the requested duration.

The default gateway deployment is one server process with four blocking workers. On a build that supports process workers, set `--gateway-workers 2` or `--gateway-workers 4` to test that specific deployment. Use `--blocking-workers` to set capacity per process. The report records the settings and checks for server process replacement during the run.

Direct requests replay the original synthetic body to the test responder under operator control. Gateway requests must expose only the expected closed facts. The same fixture computes the task results for both routes. High-assurance responses must confirm the responder's output. The per-pair delta subtracts the elapsed time of the matching direct request from its gateway request. The clock includes response-body receipt and excludes verification. The scorecard uses nearest-rank p95 and p99 of the individual deltas. This fixture measures gateway overhead with a deterministic local responder. Real model utility has its own evaluation.

- `environment.json` records the candidate revision, source hashes, package versions, CPU information and a workload hash.
- `pairs.jsonl` records both route timings, response statuses, outcome checks, schedule lag, domain and wave order for every measured pair.
- `report.json` records the checks, denominators and both routes' distributions.
- `progress.json` reports the live phase and latest completed round.

The established structural profile can be checked separately with an unscored short run.

```sh
evaluation/disconnected.sh -m evaluation.qualification.load \
  --profile structural --seconds 5 --output /absolute/path/to/structural-smoke
```

The structural runner checks exact authorized echoes and scans gateway provider bytes for the seeded email addresses. Both profiles probe a provider outage followed by recovery and exercise an owned reference under the same matter and session labels in different tenants. High assurance also checks that the 17th request receives a sanitized 429 while readiness remains available.

Recompute the measured round order, per-client differences, sample counts, status counts and nearest-rank percentiles against the frozen product checkout with `python -m evaluation.qualification.verify_load /path/to/results --checkout /path/to/frozen-gateway`. The verifier records the SHA-256 of the raw pairs and reports the duration and latency targets independently. It also accepts a short diagnostic run and labels its duration accordingly.
