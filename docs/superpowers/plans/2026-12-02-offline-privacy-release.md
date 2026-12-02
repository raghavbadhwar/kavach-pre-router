# Offline privacy release implementation plan

**Goal**  
Close the remaining product-readiness gaps starting from the verified 88/100 pair. Measure each accepted change on the same workload and retain failed checks.

**Architecture**  
Extend the existing gateway sender, protected storage, local review workbench and signed replay. Keep lifecycle authority independent from restorable content. Use the existing deterministic task verifier and an offline operator policy for the additional structural surface.

**Stack**  
Python 3.12, native AES-GCM, SQLite, OpenAI-compatible HTTP, Node 24 and Next.js. Preserve locked dependencies and require site runtimes to remain local.

**Spec**  
`docs/readiness-95.md` and the release record under `docs/superpowers/checkpoints.md`.

## Constraints and baseline

- Gateway runtime `3757a94`, workbench `c72aaca`. Preserve the 88/100 fixture results and hashes before running new cases.
- Record protected values, partial fragments, neutral values, required facts and intended dispositions before comparing the two revisions. Use fictional local wire captures only. Independent certification requires an independently authored holdout and operator.
- Keep legacy SDK contracts, credential isolation, key rotation, tenant scope, deterministic verdicts, expiry and offline install. Persist and recheck state on retry, concurrent access and restore.
- Keep customer identity, backup media expiry and provider reconciliation status explicit. Durable records and unverified third-party state must remain distinguishable to an operator.

## 1. File lifecycle

- [ ] In `tests/test_file_lifecycle.py`, capture expected rejections for unauthorized and cross-application deletion. Upload, record a provider failure, restart, retry, and assert the original is no longer retrievable or usable by reference. Repeat deletion with the same receipt. Attempt restoration from a pre-delete snapshot with the current authority ledger.
- [ ] Add a qualified deletion capability through `security.py` and `operator.py`. Put the file lifecycle journal and legal holds under the independent authority, register acknowledged derivations from `documents.py`, and expose scoped status and delete operations in `app.py`. The existing `Sender` remains the sole dispatch path. A persistent deletion intent revokes new reads before any side effect. Provider acknowledgement, local purge, review data and backup disposition have separately reported states.
- [ ] Recheck simultaneous delete and read, provider outage, expiry, restart, legal hold and rollback against actual gateway routes. Document recovery on providers lacking deletion, unacknowledged uploads, and legacy expired data.

## 2. Named review handoff

- [ ] Prove baseline lacks assigned-matter discovery and approval from a separate authorized session. Add paired replay controls for an unassigned reviewer, unrelated same-role users, sign-off order, revocation before approval, and restart recovery.
- [ ] Extend `src/lib/kavach/approval.ts` and `matters.ts` in the workbench with revocable actor resolution and encrypted matter assignments. Use the same actor identity for create, list, resume and approval. Keep legacy browser-session behavior for older records. Return minimized review evidence to managers, give the client a way to discover pending assigned matters, and retain idempotent certificates.
- [ ] Verify with separate synthetic operator sessions. Record whether named credentials, offline identity assertion verification and the user's deployed identity provider were exercised.

## 3. Accuracy, operator policy and additional document formats

- [ ] Freeze synthetic multilingual cases with annotations for labels, values, partial leaks, ambiguous holds, neutral controls and facts. Include an SDK chat, structured tools and streaming packet, and a text-layer and scanned document packet. Report public and independently authored results with their actual denominators.
- [ ] Reuse the exact-span protections in `structural_packs.py` and vocabulary in `security.py`. Repair false masks with strict contextual evidence and corresponding private-value counterexamples. Expose versioned operator settings and preview on synthetic content. Enforce a closed allowlist on tool names and reject unsupported tool types before sending or revealing data. Preserve explicit default deny for unhandled MCP and remote media.
- [ ] Add bounded DOCX text extraction and opt-in local OCR through `documents.py`. Parse headers, tables and body, test that hidden or unhandled content cannot be silently forwarded, and hold on extraction failure or unsupported layout. Measure what is installed and which languages pass on this host. Keep protected derivative generation and verified response semantics intact.
- [ ] Run source, rendered and response-projection regressions. Bind the results to the actual gateway commit and policy version.

## 4. Key custody, audit and optional operator features

- [ ] Specify the key wrapping boundary so the same key can open existing records, including a restart and rotation. Test incorrect provider keys, disabled authorities and version rollback before accepting local key wrapping. Keep hardware and remote-host acceptance dependent on the selected site.
- [ ] Export only minimized diagnostics and auditable policy outcomes. Prefer existing APIs and runbooks for queue visibility and known SDKs. Add generalization or synthetic aliases only behind explicit policy modes with exact reversible behavior and isolated tests. Any new SDK adapter must use the same gateway endpoint.

## 5. Whole release verification

- [ ] Replay the full gateway and workbench suites, provider-byte inspections, named handoff and complete signed offline lifecycle on the exact frozen pair. Store commands, source and package hashes, and egress outcomes.
- [ ] Compare latency with the same scope counts, offered load, worker topology and model settings. Repeat short load measures, then the continuous 1,800-second release gate with 16 clients. Compare p95 and p99, writer waits, restore times, provider calls and correctness. Remove an optimization that trades an unresolved tail-latency regression for a median improvement.
- [ ] Record actual results against the five readiness dimensions, track each open gate and its dependency, and leave a runnable second-host verification command. Do not apply site or independent qualification credit until separately reproduced.

## Execution record

The selected commits implemented and tested file lifecycle and restore scrubbing, cross-session named assignment and local signed identity assertions, scoped operator policy, verified file answers, English scan OCR and text-only DOCX, local key wrapping, audit export, a Node adapter and the offline comparison dashboard. Parallel CI and the lean document and compact reference changes have separate measured results.

The reopened privacy gate produced bounded grammar and ambiguity-hold improvements on the opened 48-case diagnostic. A separate fresh 24-case structural holdout failed. Keep that result with the signed candidate. Independent site verification, broad multilingual protection, physical backup media expiry, hardware custody and the sustained target-host latency gate remain open. The lab completed the matched 60-second diagnostic and the exact signed workflow and recovery checks. [Exact commits, results and replay](../checkpoints.md#offline-operations-and-performance-candidate)
