# Assemble qualification evidence

Run the assembler from a clean evaluator checkout and pass the exact frozen checkout served in the release replay and soak. Keep the generated evidence separate from source checkouts. The assembler uses journal digests, matching Git revisions, gateway source fingerprints, named passing recovery cases, reviewed routing wire, and independently recomputed soak statistics. It verifies the runtime archive against the operator's independently obtained public-key fingerprint and checks the signed gateway files, model, runtime, and lockfile against the tested candidate.

```sh
python -m evaluation.qualification.operational_evidence \
  --checkout "$FROZEN_GATEWAY" --workbench "$FROZEN_WORKBENCH" \
  --replay "$PUBLIC_REPLAY_DIR" \
  --runtime-delivery "$RUNTIME_DELIVERY_DIR" --public-key-sha256 "$EXPECTED_PUBLIC_KEY_SHA256" \
  --soak "$SOAK_DIR" --soak-namespace "$SOAK_NAMESPACE_LOG" \
  --output "$OPERATIONS_EVIDENCE"
```

Omit an unavailable optional evidence source and its paired arguments. A valid short diagnostic supplies raw timing and outage observations while remaining ineligible for latency and duration credit. Omitted blocker evidence leaves the score provisional. Use the namespace log from the same disconnected load invocation, with the same raw paired artifact directory recorded in the release record.

The cross-tenant blocker requires real simultaneous requests, process replacement, and owner and outsider readback following clean restore. The assembler requires a named passing restore test in the traced recovery JUnit or a standalone `--restored-tenants DIR --restored-tenants-test PATH` drill. The standalone drill records its command, candidate commit, source fingerprint, and evaluator test file SHA-256 in `drill.json`, plus digests of `drill.xml`, `drill-egress.json`, and `drill.log` collected in the separate loopback namespace. The passing test is `test_clean_restored_state_does_not_reveal_to_another_tenant`.

A separate `--file-expiry DIR --file-expiry-test PATH` drill uses the same format for `test_clean_restored_files_expire` with trace phase `restored-file-expiry`. Both mapping and file expiry are required for that scorecard check.

After the custodian releases the corpus, use `--holdout FILE --holdout-version v4 --candidate-capture SHARD ... --run-settings evaluation/qualification/scorecard-v4-run-settings.json`. The released corpus, each capture's source fingerprint, and the requested and effective deployments must match their frozen commitments. The V4 plan records four evaluator lanes, four single-process instances, four real-model slots, four runtime threads, and a 15-second provider deadline on both sides. Add `--baseline-checkout ARCHIVED_SOURCE --baseline-capture SHARD ...` to compare the exact historical real-model gateway. Fixture captures do not earn real-model baseline credit.

Use `--judgments` and `--metadata-counterfactuals` with the same inputs the independent grader used. Pass the pre-operations report with `--grade REPORT` to compare the recomputed result and check its input binding. The optional `--independent-review FILE` takes the named reviewer's written scope, variance, limitations, prior contributions, failed checks and missing checks. The reviewer records the exact candidate commit, source hash, holdout hash, pre-operations grade SHA-256 and formal raw pairs SHA-256. Keep the reviewer's detached signature with the record.

For the frozen V4 workspace, `evaluation/qualification/assemble-v4.sh public "$PUBLIC_OPERATIONS"` checks the signed release and the completed formal timing artifacts. It compares the active four workers' native module receipt and installed wheel provenance against the signed distribution. Once the custodian releases holdout data and the baseline and candidate captures, assemble the final evidence with the same helper.

```sh
export KAVACH_V4_RELEASED_HOLDOUT="$RELEASED_HOLDOUT"
export KAVACH_V4_CANDIDATE_CAPTURE="$CANDIDATE_CAPTURE"
export KAVACH_V4_BASELINE_CAPTURE="$BASELINE_REAL_CAPTURE"
export KAVACH_V4_CANDIDATE_GRADE="$CANDIDATE_GRADE"
export KAVACH_V4_METADATA_COUNTERFACTUALS="$METADATA_COUNTERFACTUALS"
export KAVACH_V4_INDEPENDENT_REVIEW="$REVIEW_RECORD"
evaluation/qualification/assemble-v4.sh final "$OPERATIONS_EVIDENCE"
```

The helper takes optional path overrides for fresh checkouts and alternate artifact directories. Its default inputs are the recorded frozen V4 workspace paths. Keep the completed artifacts and receipt files at those paths or supply replacements through the `KAVACH_V4_*` variables defined in the script.

Pass `$OPERATIONS_EVIDENCE` to the frozen scorer as `--operational-evidence`. Each credited check references the exact inspected files and their SHA-256 digests. [Scoring contract](scorecard.md)

## Observed V4 public assembly

The public assembly for frozen gateway `9a8e1af5ebfa59b6ee1c13edaaa5d9185faf3d64` finished successfully. Its 38 recorded checklist checks passed. The operational evidence verified zero unauthorized egress, cross-tenant isolation through clean restore, and recoverable state through interrupted upgrade and rollback. The clean public replay completed all seven phases with 428 regression tests, 70 subtests, and 20 separately traced recovery tests. The named worker test showed shared backpressure and release of admission slots after a worker was killed. The named recovery tests verified restored file expiry and same-label foreign tenant denial.

The original 1,800-second run yielded 28,816 matched timing pairs under one supervisor with four gateway processes and one blocking worker per process. Added p95 was 55.627876 ms and exceeded the frozen 50 ms target. Added p99 was 80.342614 ms and met its 150 ms target. The public assembly binds the exact signed runtime wheels, running native module receipt, namespace and raw pairs. The custodian independently records holdout, model and final score evidence.

```sh
nice -n 10 evaluation/qualification/assemble-v4.sh public /workspace/scratch/kavach-v4-public-operations.json
```

The observed public JSON SHA-256 was `94bb8e466b25ba3f9a805a9a43c980383201d0e957e075613684e4c207f133bb`.
