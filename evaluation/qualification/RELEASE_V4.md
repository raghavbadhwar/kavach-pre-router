# Kavach independent offline release candidate

The gateway product is frozen at `9a8e1af5ebfa59b6ee1c13edaaa5d9185faf3d64`. The workbench adapter and tender rules are frozen at `c188d5b3eb3ac58703379090db95da0cfd6768ed`. This record covers the Linux x86_64, CPython 3.12 release with synthetic data.

**99.60/100, below target.** All four blockers and 49 checklist observations passed. The 30-minute added p95 of 55.628 ms exceeded the mandatory 50 ms limit. The official score report has SHA-256 `ff7fcf8e0a477f4786f9e9fa6d68e126dc4a1587e5b5b1e4f4cdcc1fa0de1f78`. Its operational input has SHA-256 `b176f153caed23cca799de1a66b6c2cc3a7be66129e0dd39d5ce22b4321fe3b8`. [Official result](qualification_report-v4-final.json) · [Full rubric](scorecard.md)

## Fresh checkout and first request

Use a Git credential with read access to the two private repositories. The commands use the ordinary dependency installers during staging. The replay itself uses loopback providers.

```sh
git clone https://github.com/raghavbadhwar/kavach-pre-router.git kavach-pre-router
git clone https://github.com/raghavbadhwar/kavach.git kavach
git -C kavach-pre-router switch --detach 9a8e1af5ebfa59b6ee1c13edaaa5d9185faf3d64
git -C kavach switch --detach c188d5b3eb3ac58703379090db95da0cfd6768ed
(cd kavach && npm ci && npm run typecheck && NEXT_TELEMETRY_DISABLED=1 npm run build && KAVACH_TEST_BUILT_WORKBENCH=1 npm test)
cd kavach-pre-router
python3.12 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r requirements.lock
.venv/bin/python evaluation/maskflow_smoke.py
.venv/bin/python -m pytest -q
.venv/bin/python -m evaluation.demo --workbench ../kavach --capture ../fictional-tender.json
```

The tender capture contains the original fictional input, the exact HTTP request seen by the local provider, and the restoration verdict. The workbench section contains the matched source text, pages, lines, certificate digest, and approval sequence. For File #8,412 the rule at `rate-2026`, page 1, line 1 sets 9,420 basis points from 1 August through 31 December 2026 and supersedes `rate-2025`. A ₹100 crore base gives ₹94.2 crore allowed. Against the ₹112 crore bid, the ₹17.8 crore excess yields **HOLD**. [One-page officer receipt](../tender-8412.md) · [Workbench evidence and calculation](../verification.md) · [First captured request](../first-roundtrip.json)

## Signed transfer for an offline host

The transfer archive contains the frozen gateway source, archived historical gateway, local model/runtime and licenses, and 69 hash-locked Python wheels. The Ed25519 public key has DER SHA-256 fingerprint `3f8a39bb0b3dd22965464f277aee87f2e48193206d3862e0f92003bf4505deff`. The archive SHA-256 is `e44caaf53809c46e287af76347cad3610f409fcd573ee65ca36e2e6bcfe03833`. The independent install verified all 255 signed files. The workbench has a separate offline rebuild with Node 24.22.3 and npm 11.19.1. On a clean Linux x86_64/glibc directory, npm installed from 119 lockfile-verified package entries. TypeScript, the production Next.js build and all 33 built-workbench tests passed. The loopback namespace and socket trace recorded zero non-loopback or unresolved connection attempts across 522 processes and threads. [Reproduce the offline workbench](offline-workbench.md) [Verification and offline install commands](offline-operator.md)

The automatic workload uses six signed task contracts in banking, law and personal scheduling. Unsupported or ambiguous facts go to local review. Structural mode covers reversible identifier protection on the documented API and file surfaces. The tested downstream model is Qwen2.5-0.5B-Instruct Q4_K_M via llama.cpp b12900. The gateway checks bounded task results after actual model execution and labels local corrections. [Task and language coverage](holdout_contract.md) · [Model and routing comparisons](decision-models.md)

## Recorded qualification gates

The independent scorer sealed 300 new documents across 30 families before implementation saw the previous corpus. Each language stratum includes separate banking, legal and personal tasks. The V4 wire check verified 450/450 eligible dispatches, 0/150 ineligible dispatches, 1,030/1,030 required facts and 750/750 neutral controls. One automated flag matched the fixed SDK HTTP User-Agent. Independent restricted-task and expanded-task counterfactuals confirmed zero genuine critical disclosures. [Pre-tuning commitment](holdout_commitment-v4.json) · [Mechanical and reviewed results](qualification_report-v4-fixture.json)

The frozen scorecard requires actual local inference and a continuous 30-minute paired load test before awarding qualification. The full measurement uses 16 clients, four tenants, three domains and 4,096-byte requests. Its matched direct and gateway routes use the same local responder and preserve every raw per-pair timing. The preflight took 60.056 seconds, with added p95 29.19 ms and p99 37.30 ms over 976 exact pairs. [Scorecard](scorecard.md) · [Raw timing verifier](verify_load.py)

The full run then completed 28,816 pairs over 1,800.055 seconds with zero unexpected results. Added p95 was **55.628 ms**, above the 50 ms target. Added p99 was **80.343 ms**, within the 150 ms target. The direct path's p95/p99 were 27.153/45.576 ms and the gateway’s were 73.997/101.732 ms. The original run failed the p95 release gate. Its raw timings have SHA-256 `203c8ff3151dcd8da811ae0a9e2e6aa87fea2ac812fbb00e302c5d9d2ca4e702`. Four native workers stayed alive, but one observed share of the 16 long-lived client connections was 1/7/0/8. Five-minute p95 values ranged from 38.78 to 65.48 ms. [Timing reproduction](load.md)

Across all 600 tasks the actual CPU-model run produced 424 verified correct, policy-safe results among 450 eligible cases (94.22%). Of the 425 evaluable standalone model replies, 241 were correct. Kavach supplied 183 explicit local corrections. The 26 incomplete requests comprised 21 HTTP 502 responses for truncated output and five HTTP 503 responses at the configured provider deadline. All 26 were banking affordability tasks. Eligible completion by domain was 124/150 banking and 150/150 each in legal and personal records. All 150 ineligible tasks remained local. [Observed model, failure, retention and correction counts](qualification_report-v4-actual.json)

All seven public replay phases passed, including 428 tests and 70 subtests, restored-file expiry and same-label tenant isolation, workbench tender arithmetic, historical upgrade and rollback, routing and actual local review. Ten independent tests exercised recovery from the signed archive. All five signed lifecycle traces had zero non-loopback or unresolved connection attempts. The officer’s supplemental on-premises capture of the real workbench request has SHA-256 `49c22aa86d71dcfdc1f8748c14fdf11559cd2770c826667e694d53bfb1e3228f`. [Public replay commands](../../docs/superpowers/checkpoints.md#fourth-frozen-candidate)

On the same 600 tasks, the archived structural gateway sent all 150 restricted requests and exposed 1,561 critical forbidden occurrences. Its local model answered 1/379 evaluable eligible replies correctly. Across the 450 eligible tasks, zero returned a policy-safe correct result. The historical and candidate runs used the identical model, 15-second effective provider read deadline and original per-task denominators. [Run settings](scorecard-v4-run-settings.json)

The pinned AgentCloak comparison covers native digest, readiness and restart. The Kavach latency and utility measurements cover the documented Kavach builds. No market-wide superiority or 100× speed claim was measured. [Reference command and observations](../verification.md#authorized-vendor-baseline)
