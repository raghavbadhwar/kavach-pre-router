# Independent release verification

The gateway and workbench were tested on 1 December 2026 UTC from separate checkouts of gateway code `b5ec1bb` and workbench `c188d5b`. Python was 3.12.14 and Node was 24.22.3. Provider traffic came from fictional fixtures on loopback listeners.

## Commands

From the gateway checkout:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r requirements.lock
.venv/bin/python -m pip check
.venv/bin/python evaluation/maskflow_smoke.py
.venv/bin/python -m pytest -q
.venv/bin/python -m evaluation.demo
```

From the workbench checkout:

```sh
npm ci
npm run typecheck
NEXT_TELEMETRY_DISABLED=1 npm run build
KAVACH_TEST_BUILT_WORKBENCH=1 npm test
```

From the gateway checkout, after building the workbench:

```sh
.venv/bin/python -m evaluation.demo --workbench ../kavach
```

## Observations

| Gate | Observed result |
| --- | --- |
| Existing MaskFlow baseline | Aadhaar, PAN and GSTIN restored exactly. The neutral control stayed intact. |
| Upstream MaskFlow Gateway 0.2.1 probe | One loopback provider request, zero seeded identifiers in captured bytes, and exact restoration. The probe used a separate local service. Its contract did not supply Kavach's authenticated scope, file API, or residency policy. |
| Workbench baseline | 16 tests passed across 7 files before changes. Typecheck and build passed. |
| Workbench release | 33 tests passed across 9 files, including 8 production HTTP tests. Typecheck and build passed. npm reported an existing esbuild install-script warning. TypeScript updated a build cache in the verification checkout. |
| Gateway release | Hash-locked installation and `pip check` passed. All 63 tests and 52 subtests passed. The standalone and paired demos exited successfully. |
| First gateway round trip | Zero seeded protected values in one actual provider request. The four identifier types restored exactly. The neutral reference was preserved, with zero false positives on that one control. |
| Routing and persistence | Separate listeners and a real gateway process replacement exercised stable scope tokens, expiry, concurrent ownership, isolation, unknown policy, outage, retry and the allowed closed projection. |
| Paired end-to-end demo | File #8,412 held for review at ₹94.2 crore allowed and ₹17.8 crore excess. The outage returned the same checks. Analyst and manager approvals released the fingerprinted record. On-premises, outage, and custom runs each sent zero external requests. One authorized synthetic projection reached the simulated external listener. |

[Exact fictional gateway capture](first-roundtrip.json) · [Paired replay evidence](paired-replay.json) · [Pinned dependencies](../requirements.lock) · [Upstream notices](../docs/THIRD_PARTY_NOTICES.md)

The real socket suite covers both streamed APIs, split placeholders and UTF-8, structured function requests and results, strict parallel tool completion in the OpenAI SDK, model listing, embeddings, and all four file formats. It checks actual multipart bodies and filenames, exact original files on authorized retrieval, and cross-scope rejection. A privacy regression checks the literal representation of numbers kept inside raw tool JSON. Storage and runtime logs are checked for the seeded values and key material. Officer exports use sanitized audit references while the officer can inspect original source quotes in the local workspace.

The workbench checks the original 94.2% rule at its source, dated supersession and expiry, absent or ambiguous clauses, the ₹1 boundary, and a fractional cap rounded down to the maximum whole rupee. Gateway adviser fixtures cover the 0.75 cutoff, malformed probabilities, invalid evidence handles, and preserved deterministic outcomes.

The test providers do not evaluate live model accuracy, calibration, or production latency. OCR, provider-managed response state, and live hosted decision inference were outside this release. The synthetic identifier corpus cannot establish general PII detection accuracy.

## Authorized vendor baseline

```sh
env -u DOCKER_CONTEXT -u DOCKER_DEFAULT_PLATFORM DOCKER_HOST=unix:///var/run/docker.sock \
  python3 evaluation/check_reference.py
```

Docker Engine 29.9.2 ran AgentCloak 1.0.0 on native `linux/amd64`. Initial startup reported healthy after the container start at 14:32:08.736223524 UTC. Restart reported healthy after the process start at 14:32:12.622385115 UTC, with the same secret and mounted volume during the check. The script removed its disposable container and volume after verification.

| Digest | Value |
| --- | --- |
| OCI index | `sha256:7fc194df4a27f3acbee7a47a85d6b957610a8f6f58eef729d4f1b3a6167d7d00` |
| Native manifest | `sha256:4cef0de9a4779b8f93776d354b6ec2453865da2940c22f4a53c487a55ca4f825` |
| Native config | `sha256:aba8a9a13b0c9ff782ae9e577a334da8af85b1c4ba85a6a7f922289581704808` |

The publisher lists 31 January 2027 UTC as the preview's last working day. The independent service has no dependency on the vendor container. [Release record](../reference/agentcloak-1.0.0/release.json)
