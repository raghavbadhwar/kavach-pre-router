# Kavach product readiness

The starting assessment was 78/100 against the multi-industry, fully air-gapped product goal. V11's 99/100 applies to its frozen six-task qualification. The target below is 96/100 on the same product rubric. Re-score one signed gateway–workbench pair after all required gates pass.

## Release gates

| Order | Area | Baseline → target | Required evidence |
| --- | --- | --- | --- |
| 1 | Privacy and vault | 23 → 25/25 | Cache controls on sensitive responses through both profiles. Scoped save, restore and revocation. Explicit file deletion and retention for originals, provider derivatives and backups. No seeded disclosures in wire captures, errors or audit records. |
| 2 | Workbench | 13 → 19/20 | Dedicated adviser credential with no submit or reveal privilege. Per-actor local authentication for approvals. Encrypted durable state, resumable workflow and repeat-safe approval across restart. Exact deterministic File #8,412 result with and without an adviser. |
| 3 | Air-gapped deployment | 16 → 19/20 | Signed paired assets, independent trust-root verification, fresh offline install, upgrade, rollback and backup recovery. A second operator reproduces it on the intended isolated deployment. |
| 4 | Industry coverage | 14 → 19/20 | Fresh held-out finance, legal, healthcare and employee workflows. Benchmark by language and input surface. Require zero critical disclosures on the fixtures, at least 98% required-fact retention, and at most 5% neutral false masks. Audit protected fragments and justified holds. |
| 5 | Performance | 12 → 14/15 | Repeat V11's paired 16-client 30-minute workload with the candidate's signed topology. Add a concurrent writer workload and successful tail-latency comparison against V11. Preserve the release p95/p99 limits, correctness and provider call counts. |

Checkpoint the exact source and artifact hash after each gate. A failure reopens the affected gate and dependent checks. Keep the failure and regression fixture, diagnose the smallest invariant that failed, then retest the deployed path. A published qualification remains specific to its source, package, topology, corpus and measured operation.

## Competitive gaps

| Reference | Relevant documented capability | Kavach priority |
| --- | --- | --- |
| AgentCloak Pre-Router | Base-URL integration, conversation continuity, configurable detection guards, multiple file formats, stream-safe restoration and content-free telemetry. The commercial Server advertises air-gapped deployment. | **Important.** Versioned operator-controlled protection policies and reliable review state. **Good to have.** More file formats and SDK compatibility. [Pre-Router docs](https://docs.incountry.com/agentcloak/agentcloak-pre-router/) · [Server deployment](https://incountry.com/products/agentcloak-desktop/) |
| Limina | Separate PDF approaches for text and rendered pages, including OCR and redacted document output. | **Good to have.** DOCX and layout-aware OCR in separately qualified modules. They become important when a site needs scanned intake. Measure hidden layers, headers and mixed-script text. [PDF processing](https://docs.private-ai.com/configuration-and-operations/working-with-files/processing-files/pdf-comparison) |
| Kong with Skyflow | Gateway enforcement with explicit de-identification and re-identification privileges. | **Important.** Separate submission, review, restore, deletion and service identities. Integrate the site's local identity provider for named operators. [Kong/Skyflow](https://developer.konghq.com/plugins/skyflow-ai-data-control/examples/deidentify-and-reidentify/) |
| Presidio | Extensible recognizers, transformation operators, and separate text, image and structured-data paths. | **Important.** Operator-managed offline rule and detector packs, with pack-specific recall and utility evidence. **Good to have.** A local preview of policy changes on a representative corpus. [Presidio](https://presidio.dataprivacystack.org/) |
| HashiCorp Vault Transit | Versioned encryption keys and key rotation with a separate operator API. | **Good to have.** Customer-controlled local key wrapping and separation of security operator and application roles. An HSM integration becomes important where the customer requires it. [Vault Transit](https://developer.hashicorp.com/vault/docs/secrets/transit) |

Additional **important** work includes file-deletion receipts with retry and provider reconciliation, durable operator audit export, and qualified file-based answers where downstream decisions depend on them. For agent deployments, qualify an explicit tool and MCP allowlist, protected call arguments, and complete denial of unhandled content before any dispatch. **Good-to-have** work includes local queue visibility, additional policy actions such as irreversible redaction and generalization, accessible SDK error details, and multi-host deployments with mutually authenticated transport. **Nice-to-have** work includes natural-language surrogates, extra SDK adapters, and dashboards for comparing case mixes. A vendor's product documentation describes its supported features. Kavach accuracy remains governed by its own observed fixtures.

## Remaining acceptance work

1. Trace each file from intake through local vault, review snapshots, masked provider derivative and backup. Introduce an independently authorized deletion operation with a persistent receipt. Verify partial failure, provider retry, concurrent use, legal holds and backup restore against the receipt. Treat backup expiry and provider acknowledgement as distinct states in the receipt.
2. Build the industry holdout before opening it to detector development. Include unlabeled names and addresses, multiword and multilingual identifiers, repeated aliases, mixed layouts, structured tools, split stream events and the supported file formats. Report dispatch, justified hold, full and partial disclosure, false masks and required-fact retention separately for each input surface. The structural profile and the high-assurance closed-task profile need separate evidence.
3. Qualify workbench restart and review handoff under the site's offline identity model. A pending matter should be discoverable by the authorized operator, and another operator should see only the evidence that their role and matter assignment permit. Preserve approval and prior revocation across backup recovery.
4. Have a second operator install and recover the same frozen pair from the transfer on the intended disconnected host. Pin the host runtime prerequisites and package the offline operator install instructions. On that topology, compare continuous 30-minute load, verify availability and p95 and p99, then audit the paired receipts for one release decision.

## Run the paired candidate

Use the gateway's verified CPython 3.12 environment and the workbench's pinned Linux x86_64 Node/npm toolchain. Run from the gateway checkout with a production workbench build.

```sh
python -m evaluation.qualification.paired_workbench \
  --workbench /absolute/path/to/built/workbench --node /absolute/path/to/node
```

To prepare a transfer, use the existing [signed gateway packaging steps](../evaluation/qualification/offline-operator.md). Stage npm with `npm ci --cache /private/empty/npm-cache --no-audit --no-fund` from the exact workbench checkout. Archive and sign the pair. Use a fresh output directory. Keep private keys and state separate from all release files.

```sh
python -m evaluation.qualification.paired_release assemble \
  --gateway /private/transfer/gateway.tar.gz \
  --workbench /absolute/path/to/workbench --workbench-revision WORKBENCH_COMMIT \
  --npm-cache /private/empty/npm-cache \
  --private-key /private/signing.pem --public-key /trusted/public.pem \
  --destination /private/transfer/paired
```

The receiver obtains the expected signing-key fingerprint independently. Verify the outer signature and artifact digests offline. Run a clean replay with the host's trusted Node, npm and CPython. The runner verifies both manifests, builds with a local npm cache, installs Python dependencies from signed wheels, and runs the scoped gateway and durable workbench workflow.

```sh
export KAVACH_LAB_PYTHON=/absolute/path/to/trusted/python3.12
evaluation/disconnected.sh -m evaluation.qualification.egress \
  --phase paired-offline-replay --output /private/evidence/egress.json -- \
  -m evaluation.qualification.paired_release replay \
  --release /private/transfer/paired --public-key /trusted/public.pem \
  --public-key-sha256 INDEPENDENT_FINGERPRINT --output /private/evidence/fresh-install \
  --node /absolute/path/to/node --npm /absolute/path/to/npm
```

The runtime expects a private state directory and a private 32-byte hex state key. Put the file-backed workbench and gateway stores on local persistent storage. Provision separate personal analyst and manager credentials in the workbench's private local roster. An atomic roster replacement revokes the removed credentials and preserves the existing audit records. The gateway operator issues a short-lived `advise`-only credential and can revoke it through the existing ledger. Rotate the token file atomically before it expires. A gateway outage leaves the workbench's deterministic verifier available.

## Rust decision

Keep V11's encrypted row format, authenticated data, expiry semantics and rotation checks. V11 already calls a native AES-GCM backend. Measure transaction hold time and lock waits before changing languages. The selected candidate batches scoped reads during restore and retains the existing vault write transaction. The rejected writer-batch experiment improved median wait and worsened lock wait at p95 with eight concurrent writers. Only prototype a narrow native batch if profiling still shows a material Python bottleneck. Gate it on a measured gateway gain, unchanged encrypted-row compatibility, and signed offline recovery tests.
