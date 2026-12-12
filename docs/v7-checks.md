# V7 developer checks

Use the repository's prepared Python 3.12 environment. From the project root, run the focused check while editing.

```sh
.venv/bin/python -m evaluation.check_v7 --smoke
```

This checks contextual masking, credentials, outbound filtering and the runner itself. It uses the current files, including uncommitted edits, and leaves `tested_commit` empty. It also works from an extracted source archive.

## Full Python regression

Run from a clean Git checkout. Prepare the [offline detector assets](local-ner.md), Node, the native Codex CLI, the verified Linux proxy, Bubblewrap, Poppler and English Tesseract. Export the absolute paths for your local installation. The paths below are examples.

```sh
export KAVACH_TEST_NER_DIR=/opt/kavach/standard
export KAVACH_TEST_COMPACT_DIR=/opt/kavach/compact
export KAVACH_TEST_GLINER_DIR=/opt/kavach/gliner
export KAVACH_TEST_HAPROXY_ROOT=/opt/kavach/proxy
export KAVACH_TEST_CODEX_EXECUTABLE=/opt/codex/bin/codex
.venv/bin/python -m evaluation.check_v7 > ../kavach-regression.json
```

Keep the report outside the checkout. The runner tests a temporary archive of the recorded commit. Three workers use the [CI partition](../evaluation/pytest_shards.py). Each hashes the same sorted test list before partitioning. A successful result requires consistent collection hashes, complete test counts, zero skipped or failed tests, and a clean checkout at the same commit when the run ends. The 15-minute timeout applies to each parallel worker.

Each worker has a private home and temporary directory. The launcher passes only the executable search path, language settings and the listed asset paths, plus `KAVACH_NATIVE_LIB` and `KAVACH_TEST_OCR_TESSDATA` if set. It sets test-specific variables itself. No cloud key is required. The report omits test output and parameters and lists affected test modules when available. Run a failing module separately in a private terminal for details.

This command covers Python regression only. Run the synthetic demo, privacy benchmarks, latency checks and site acceptance separately. Keep latency measurements outside the parallel test run to avoid CPU contention.
