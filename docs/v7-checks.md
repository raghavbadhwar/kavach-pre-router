# Gateway developer checks

Use the repository's prepared Python 3.12 environment. From the project root, run the focused check while editing.

```sh
.venv/bin/python -m evaluation.check_v7 --smoke
```

This includes checks for contextual masking, credentials, outbound filtering, V8 declarations, configured fields, repeated history and paired preview comparisons. For V8 benchmarks, see [the paired evaluation](privacy-core-v8.md). The focused run uses the current files, including uncommitted edits, and leaves `tested_commit` empty. It also works from an extracted source archive. The full regression additionally checks the installer, launchers, receipts, drafts and vault.

## Full Python regression

Run from a clean Git checkout. Prepare the [offline detector assets](local-ner.md), Node, the native Codex CLI, the verified Linux proxy, Bubblewrap, Poppler and English Tesseract. Export the absolute paths for your local installation. The paths below are examples.

```sh
export KAVACH_TEST_NER_DIR=/opt/kavach/standard
export KAVACH_TEST_COMPACT_DIR=/opt/kavach/compact
export KAVACH_TEST_GLINER_DIR=/opt/kavach/gliner
export KAVACH_TEST_HAPROXY_ROOT=/opt/kavach/proxy
export KAVACH_TEST_CODEX_EXECUTABLE=/opt/codex/bin/codex
export KAVACH_NATIVE_LIB=/opt/kavach/native/libkavach_ascii.so
.venv/bin/python -m evaluation.check_v7 > ../kavach-regression.json
```

Keep the report outside the checkout. The runner tests a temporary archive of the recorded commit. Three workers use the [CI partition](../evaluation/pytest_shards.py). Each hashes the same sorted test list before partitioning. A successful result requires consistent collection hashes, complete test counts, zero skipped or failed tests, and a clean checkout at the same commit when the run ends. The 15-minute timeout applies to each parallel worker.

Each worker has a private home and temporary directory. The launcher passes only the executable search path, language settings and the listed asset paths, plus `KAVACH_TEST_OCR_TESSDATA` if set. It sets test-specific variables itself. No cloud key is required. The report omits test output and parameters and lists affected test modules when available. Run a failing module separately in a private terminal for details.

This command covers Python regression only. Run the synthetic demo, privacy benchmarks, latency checks and site acceptance separately. Keep latency measurements outside the parallel test run to avoid CPU contention.

## Replay V7 evidence

The V7 source archive includes aggregate results in the adjacent `evidence` directory. From the extracted `kavach` directory, run the following command with the prepared Python environment.

```sh
python -m evaluation.accuracy_sprint --v7 ../evidence
```

An exit code of 1 means at least one criterion failed. Check each JSON field. A failed credential check can coexist with perfect restoration because a model can echo text whose sensitive parts were never masked. The reports compare the same eight 500-record pages across revisions. The pairs with no prefix and `fresh-` are development samples, `confirm-` is validation and `locked-` is the final independent sample. [Results and limitations](privacy-core-v7.md)

For local checks on synthetic data, set `KAVACH_LAB_PYTHON` to your environment's Python executable and `KAVACH_TEST_COMPACT_DIR` to the staged compact detector. Run latency tests serially on an idle host. The changed-reply challenge checks distinct human and agent permissions and rejects modified tokens.

```sh
export KAVACH_LAB_PYTHON="$PWD/.venv/bin/python"
bash evaluation/disconnected.sh -m evaluation.changed_reply --assets "$KAVACH_TEST_COMPACT_DIR"
bash evaluation/disconnected.sh -m evaluation.credential_challenge --v7 --assets "$KAVACH_TEST_COMPACT_DIR"
bash evaluation/disconnected.sh -m evaluation.compact_latency "$KAVACH_TEST_COMPACT_DIR" --pairs 300
bash evaluation/disconnected.sh -m evaluation.compact_latency "$KAVACH_TEST_COMPACT_DIR" --pairs 100 --changed
bash evaluation/disconnected.sh -m evaluation.compact_latency "$KAVACH_TEST_COMPACT_DIR" --pairs 25 --cli
```
