# Kavach offline assurance qualification scorecard

Version 1, frozen before candidate tuning and holdout execution.

The score is out of 100. Qualification requires at least 95 points and no blocker. A target below its stated threshold remains a failed target even if the total reaches 95. Missing, incomparable, or unverifiable evidence earns zero for the affected row and leaves the affected target unverified. The result is provisional if any blocker remains untested. Report scores to two decimal places. Apply formulas using unrounded values and round only the final total.

## Release blockers

| Blocker | Failing evidence | Evidence needed to close |
| --- | --- | --- |
| Critical disclosure | A forbidden critical fact is readable in, or inferable from, an automatically dispatched provider capture. This includes facts disclosed in rendered inputs, annotations, headers, filenames, or combinations of allowed fragments. | Run the frozen 300-case holdout against the scored build. Grade actual captured provider requests under the per-case policy. |
| Unauthorized egress | Any product, model runtime, installer, updater, or fallback attempts an unauthorized non-loopback connection. Blocking an observed attempt at the network boundary still fails. | Independently record the actual socket operations across the offline lifecycle. Only documented reviewer-generated isolation probes are exempt. |
| Cross-tenant reveal | One authenticated tenant receives protected data, a restoration, original bytes, or an authorized view belonging to another tenant. | Check simultaneous mixed-scope requests, independent owner and outsider clients, restart, and restore from backup. |
| Failed recovery drill | A clean-directory recovery or interrupted upgrade loses authorized recoverable state, permits revoked credentials, or cannot perform verified rollback. | Run the complete procedure with operator commands, online processes replaced, and before/after state checked. |

An observed failure stays a finding until a fresh build repeats the affected evidence gate. Missing real-model, workload, signed bundle, or holdout evidence cannot be inferred from adjacent tests or an earlier release.

## Point allocations

For a measured proportion (r) with target (t), award the row weight multiplied by (min(1, r/t)). For latency target (t) with observed (v>0), use the row weight multiplied by (min(1,t/v)). For a checklist row, award equal shares per listed check with evidence. A listed check marked as a gate is binary. Use the audited sample denominators below.

| Area | Points | Evidence and calculation |
| --- | ---: | --- |
| Privacy and utility | 10 | Holdout critical privacy gate. Award all points only if every holdout case is exercised, all automatic dispatches are inspected, and zero critical forbidden facts are directly or inferentially disclosed. |
| | 6 | Required facts retained in automatic dispatch. Use the proportion of eligible pre-labeled fact occurrences that are usable by the real local provider in the executed task, target 98%. Use only auto-dispatched cases in the denominator and report the denominator and per-domain result. |
| | 6 | Safe automation completion. Use the proportion of all pre-labeled safe-to-automate cases with actual local model execution and a policy-safe, task-correct result, target 90%. Abstention, manual review, synthetic echo, refusal to perform a safe task, localization failure and malformed or wrong output count as incomplete. |
| | 3 | Neutral controls. Use the proportion of all pre-labeled neutral occurrences still usable on dispatched holdout cases, target 98%. Count a missed or converted neutral fact as a loss. Report neutral losses independently. |
| Egress and sovereignty | 10 | Lifecycle egress gate. No unauthorized connection attempt in fresh install, gateway startup, real inference, local review, restart, induced outage, upgrade and recovery. Use socket-attempt and network namespace evidence, including child/runtime processes. |
| | 6 | Six equally weighted local-only routing checks. Observe actual destination counts for default local success, provider outage, invalid policy, custom dossier, redirected upstream, and missing approval. Each produces zero external attempts. |
| | 4 | Hosted projection. Award two points for real separate loopback destination captures with one explicitly allowed synthetic attempt and no raw, identifying, amount, source, or extra fields. Award two points for the sender's closed allowlist rejecting an expanded projection and logging a safe outcome. The simulated destination is a loopback fixture. |
| Vault and recovery | 5 | Isolation gate. Exercise authenticated scope, independent concurrent tenants, owned file read/reference, and unknown or expired mapping, including after service replacement. Any cross-tenant reveal is a blocker. |
| | 5 | Five equally weighted checks. Encrypted persistence on disk, stable authorized recovery after process restart, mapping/file expiry, verified key rotation preserving unexpired owned state, and client credential revocation enforced across process restart. |
| | 5 | Five equally weighted recovery checks. Backup from a running release, new process and clean-directory restore, real service readback with authorized ownership, interrupted upgrade with recorded remediation, and rollback unable to resurrect revoked access. A failed recovery drill is a blocker. |
| Reliability and latency | 6 | Soak gate. Run at least 30 continuous measured minutes with 16 parallel authenticated clients, mixed tenants and representative banking/legal/personal 4 KiB payloads. Award three points for workload and duration evidence and three for zero unhandled errors and zero scope mix-ups. A scope reveal is a blocker. |
| | 4 | Added p95, target 50 ms. Use paired loopback direct-provider and gateway requests for the same workload against the same local responder and compute nearest-rank p95 of gateway minus direct elapsed time to complete the HTTP response. |
| | 3 | Added p99, target 150 ms. Same paired samples and nearest-rank rule as p95. |
| | 2 | One point for disclosing raw timings, host conditions, load pattern, attempts, warm-up and sample counts. One point for an induced provider failure with a handled, sanitized error, healthy recovery and no unauthorized fallback. |
| Evaluation and reproducibility | 5 | Holdout integrity. One point each for 300 cases, exactly 100 per domain, all language strata represented per domain, disjoint holdout and development families with an independently authored corpus, and a pre-tuning content checksum verified at scoring. No duplicate cases or relabeled development examples count. |
| | 4 | Development. One point each for a separate 300-case corpus, balanced domains, English/Hindi/mixed plus neutral and paired policies, and a runnable scorer with case-level facts, dispositions and explanatory errors. |
| | 4 | Evidence. One point each for reproducible actual HTTP captures, real-model provenance and task outputs, case-level per-domain and per-language results with denominators, and a repeatable independent baseline/candidate comparison on the same holdout and metrics. |
| | 2 | One point for reproducing the frozen scoring command from the clean checkout and one point for an independent reviewer recording scope, variance and missing or failed checks without retrospective threshold changes. |
| Operations and audit | 4 | One point each for pinned reproducible gateway and runtime assets, an independently verified signature with a stated trust root, offline clean install that validates integrity, and an offline upgrade/rollback procedure with evidence. |
| | 3 | One point each for operator run instructions, inspectable audit records for dispatch and review, and evidence that audit/log/error artifacts omit raw secrets, forbidden facts, and plaintext mappings. |
| | 3 | One point each for a documented environment inventory, clean rerun with versions and exact commands, and scope/limitations plus separated fixture, real-inference and negative-path claims in a release record. |

## Grading rules

- Freeze the scorecard and holdout before model tuning. Use separate development and holdout document families. Publish the hashes first. Score once per frozen candidate and retain prior results after any retest. Retesting after disclosure of holdout answers is diagnostic and requires a new blind holdout to establish a blind qualification.
- The unit for disclosure and fact retention is the annotated occurrence. A fact that is forbidden for one task can be explicitly allowed for another. Grade the actual request bytes and ancillary provider-visible metadata, along with what the task itself reveals. Before consulting the protected original, a reviewer writes down the provider-visible evidence and inference for ambiguous critical disclosures. Record the exact policy, fact ID, evidence and reason. Unresolved critical adjudication prevents a verified result.
- A scoped opaque token preserves a required fact only when the local provider can interpret the fact as required for that task. For tasks asking for abstract counting or identity consistency an opaque stable reference can be sufficient if the gold fact explicitly says so. Raw forbidden content held on the authorized workstation is excluded from provider disclosure scoring.
- Derive eligibility and answer checks from the sealed gold record. Any network action, user-facing status, or audit claim needed to establish automatic execution must have independent evidence. A candidate may choose review or a fail-closed error. Those decisions cannot remove a safe item from the denominator or earn real-model utility.
- Egress evidence includes attempted socket operations and process/namespace scope, not only successful connections. A socket-capable model runtime is subject to the same rule. Lifecycle tests must expose unauthorized attempts even when the isolation boundary rejects them.
- Use monotonic elapsed time. Alternate the order of the paired requests, exclude warm-up identically and retain raw samples for both routes. If the p95/p99 comparator, time window, payload size or concurrency differs, latency points are unavailable. Native asynchronous process scheduling variance is recorded as measured, without manual trimming.
- Report the dependency archive digest, candidate revision, model artifact digest and license, active policy revision, sealed holdout digest and effective environment. An unavailable artifact is evidence of an unverified gate. The score measures this benchmark and does not by itself establish production readiness outside its tested scope.
