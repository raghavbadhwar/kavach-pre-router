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

After the custodian releases the corpus, pass `--holdout FILE --holdout-version v3 --candidate-capture SHARD ...` to recalculate case and stratum coverage. The released bytes must match the frozen checksum. `--judgments` and `--metadata-counterfactuals` take the independent grader's exact inputs. Add `--grade REPORT` to compare the clean recomputation with that report and `--baseline-capture SHARD ...` for the separate historical real-model captures. Fixture-only baseline captures provide no real-model baseline credit. Keep the independently authored review and unresolved findings with the final score record.

Pass `$OPERATIONS_EVIDENCE` to the frozen scorer as `--operational-evidence`. Each credited check references the exact inspected files and their SHA-256 digests. [Scoring contract](scorecard.md)
