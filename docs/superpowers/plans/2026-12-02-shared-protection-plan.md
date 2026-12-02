# Shared protection analysis for the structural profile

The baseline runtime is `df992ee488458cee2328dc13ab06e5460a15cbc1`. The opened 24-case diagnostic returned 4 complete passes, 22 missed sensitive occurrences, five partial disclosures, and zero of five expected holds. The policy preview reported zero for an address that the wire path protected.

## Implementation

1. Put deterministic detection, explicit value binding, and span merging in a request-local analysis layer. Use the existing OpenAI protocol walker for preview and dispatch. Preserve global references to typed values inside conversation inputs, and evaluate each distinct string at most once per phase. Pass the selected spans into the vault, which still owns scope checks, aliases, token lifetimes, and encryption. Apply the same analysis to structural uploads while keeping their existing reversible file contract.
2. Improve explicit bilingual field assignments and support recognized withholding instructions for more opaque identifier formats. Use the smallest context needed to distinguish a privacy instruction from routine scheduling or operational work. Hold before provider dispatch. Unknown free text remains a residual risk of the structural profile. Route sensitive tasks with this requirement through the qualified profile and its existing review workflow.
3. Report policy outcome, selected span counts, and unresolved file references from the offline CLI. Run protocol shape checks under the same policy without a database, provider, or source attachment access. Synthetic alias preview can use surrogate stand-ins. Production checks still cover collisions against the actual scoped substitutes.
4. Verify with synthetic HTTP captures, including prohibited dispatch, unchanged neutral wording, scope, tool JSON and exact recovery. Replay existing public fixtures and the opened diagnostic and run the full suite. Measure repeated text and ordinary inputs separately, recording CPU and vault work. Leave a new independently authored holdout, a newly signed release install, and the intended-site gate explicitly pending until each is tested.

## Follow-on sequence

- Add independently held-out cases covering out-of-vocabulary names, aliases, bilingual text, compound identifiers, and OCR before further tuning. Report full and partial disclosures separately per class, document type, and language. Track overmasking, hold precision, and exact recovery independently.
- Evaluate a local entity model and its quantized variants against those gates. Keep model startup, memory, and tail latency visible. Use abstention and local review when the selected model cannot support the required release policy.
- Profile the qualifying workload at the intended site. Reduce token-store transactions only after measuring contention and checking file renewal, revocation, key rotation, and restart behavior. Keep the existing vault implementation unless profiling and an equivalent prototype demonstrate a benefit worth its deployment cost.
- Rehearse disconnected installation, recovery and upgrades for the signed gateway and workbench as an exact pair. Qualify the site identity provider, key custody, backup erasure, long-run performance, and operational controls before raising the readiness rating.

## Verification and repair loop

1. Freeze the code revision, policy version, dependencies and release inputs. Let a separate evaluation owner freeze and hash a new corpus before the candidate is run. Match the baseline and candidate by input, destination, concurrency, and hardware.
2. Run protocol, review, vault and file lifecycle tests. Run the public suites through a synthetic provider. Run the sealed corpus through the same provider and grade the actual wire for full and partial disclosures, false holds, false masks, required facts and recovery. Compare isolated timings only after all required correctness checks are complete.
3. For each failure, record the failing surface and assign it to declaration and normalization, detection, admission, restoration or infrastructure. Turn opened failures into regression tests. Retry infrastructure failures in a clean environment. Re-run the affected checks after each fix, and qualify the next frozen candidate on a new held-out corpus.
4. Keep the candidate out of promotion while any required criterion in the readiness plan is open. Repeat offline install, recovery and upgrade with the selected signed pair and a second operator. Complete the sustained workload on the intended deployment. Record each result and resume from the first open gate when the required site resources are available. [Readiness criteria](../../readiness-95.md)

## Next simplification pass

- Keep the protocol walker and the shared span plan as the entry points. Consolidate repeated typed validation and projection rules in the qualified task definitions once fixture bytes and signature inputs can be compared before and after the change.
- Keep exact wire recovery and key rotation tests in the scope of any vault change. Track duplicate logic and production lines separately from tests. Measure no-op, repeated text, and unique text with concurrent writers before changing scope validation or transaction boundaries.
