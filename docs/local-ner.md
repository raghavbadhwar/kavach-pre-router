# Optional offline English NER

Choose one primary detector. All three run locally with pinned weights and tokenizers. Deterministic checks remain active. Benchmark the intended document types before enabling cloud use.

| Policy `ner_profile` | Installer flag | What the detector adds |
| --- | --- | --- |
| `compact` | `--with-compact-ner` | Small BERT with 24 PII categories plus a [trained identifier classifier](privacy-core-v5.2.md) for digit-bearing tokens |
| `gliner` | `--with-gliner` | GLiNER small INT8 with 26 English labels and overlapping span windows |
| `standard` | `--with-ner` | Original person, organization and location model |

Use `--ner-assets DIR` to point to a previously staged directory. A configured directory enables detection. Set the optional profile in the private policy to enforce that model. Setup retains the configured directory across credential renewal. For an offline target, prepare the wheels and assets on a connected staging host and follow [the transfer procedure](../evaluation/qualification/offline-operator.md).

Manual example for the compact profile on a connected staging host.

```sh
.venv/bin/python -m pip install --require-hashes -r evaluation/local-ner-requirements.lock
.venv/bin/python -m evaluation.stage_local_ner /path/to/local-ner --profile compact
KAVACH_TEST_NER_DIR=/path/to/local-ner .venv/bin/python -m pytest -q tests/test_local_ner.py
```

The lock is generated with `uv pip compile evaluation/local-ner-requirements.in --constraint requirements.lock --python-version 3.12 --universal --generate-hashes -o evaluation/local-ner-requirements.lock`. It constrains packages also present in the main lock. The staging script downloads only the two fixed artifacts, validates their hashes and writes them to the specified directory. Retain them for offline deployment. Runtime uses no model hub or network and executes no remote Python code. The loader verifies both assets again and fails closed when an asset is missing, altered or unusable.

`load_ner(directory)` returns a callable that accepts text and returns half-open Python character spans. Inputs are bounded to 65,536 characters and 8,192 tokens. The BERT profiles use 510-token windows with 64-token overlap. For GLiNER see [the adapter limits](gliner-v5.md). Over-limit inputs, malformed output and inference errors raise `GatewayError(422, "local_ner_unavailable")`. Callers must hold the request on this error, and combine returned spans with their existing privacy rules. The assistant runs the detector on incoming text and generated content when `KAVACH_ASSIST_NER_DIR` points to the staged directory. The managed launcher sets this on serve. Set `ner` to true in the policy to require the directory even when the environment variable is missing. Model inference is CPU-bound.

## Provenance and notices

The [pinned model registry](../kavach_prerouter/local_ner.py) records the exact revision, weights and tokenizer SHA-256 for every model. The staging script and runtime use that same registry. No vendor Python is run. Retain the corresponding licenses and notices when distributing staged assets.

- Compact uses [ONNX Community’s INT8 export](https://huggingface.co/onnx-community/bert-small-pii-detection-ONNX/tree/6cb4e77c2b2c7f81e731b88cffa9b7a6fc675a4c) of [Gravitee BERT small PII detection](https://huggingface.co/gravitee-io/bert-small-pii-detection). The export declares Apache-2.0.
- GLiNER uses [the Blinkwrite INT8 export](gliner-v5.md) under Apache-2.0.

- Model: [Xenova/bert-base-NER](https://huggingface.co/Xenova/bert-base-NER), quantized ONNX at revision `8e892123e8b7c2c0c2bd1dcb598b7d244c4e53aa`; based on [dslim/bert-base-NER](https://huggingface.co/dslim/bert-base-NER). Model card declares MIT. Model SHA-256: `caaee70a5518ec7f9e46e5308fcc9263a8c227703a9ce46cf61c69a552349648`; tokenizer SHA-256: `343989712a36cd8b253efeaf8baf6a08b9d2583f78e395e83832e8ee9f8d8ee1`.
- Direct runtime packages: ONNX Runtime 1.22.1 (MIT) and Hugging Face Tokenizers 0.21.4 (Apache-2.0). The separate lock records exact versions and hashes of all transitive packages. Applicable transitive licenses include MIT, Apache-2.0, BSD, MPL-2.0, Zlib and CC0; consult the installed distributions' license files when redistributing them.

## V6 compact behavior

The compact profile supplements the identifier classifier with a local
phrase list learned from synthetic training records, financial and personal
attribute patterns, and contextual checks. It detects words in text and
does not assign an attribute to an individual. It can miss unfamiliar terms
or obscure useful words. Review sensitive text and use explicit private
values for known secrets. Compact and GLiNER now use up to two ONNX
intra-op threads when the process has affinity to multiple CPUs. Test under
the deployment CPU quota and concurrency level.

### V6.2 context detector

Use the V6.2 archive or source commit `01e435b` for the earlier weights and trainer.

### V6.3 context detector

The compact profile also loads a 2 MiB classifier from
`kavach_prerouter/context.bin`. Keep this file with the Python sources.
Missing or modified weights cause a hold. The standard and GLiNER profiles
do not load it. The classifier adds candidate spans. It cannot authorize a
cloud request. Its confidence thresholds depend on token shape and context,
so short numbers, ordinary words and text near blanked placeholders can
still be missed. Review both the masked payload and retained task facts.

To reproduce the weights, prepare the pinned training environment and
NVIDIA training Parquet file in the [training guide](privacy-core-v5.2.md).
Run from the repository root.

```sh
OPENBLAS_NUM_THREADS=1 "$work/venv/bin/python" -m evaluation.train_context "$work" "$work/context.bin"
"$work/venv/bin/python" -m evaluation.train_phrases "$work" > "$work/phrases.py"
cmp "$work/phrases.py" kavach_prerouter/_verified_phrases.py
sha256sum "$work/context.bin" kavach_prerouter/context.bin
```

The shipped file has SHA-256
`cfcd9fca1ad95462ed0f7a8e6f302e832ae4d2ff665d58368d1239c4f0e04845`.
The trainer prints token-level calibration diagnostics. See the
[release evaluation](privacy-core-v6.3.md) for full-span and document results.


The classifier uses hashed token and neighbor features. An uncertain
alphabetic token can trigger a phrase check on the same text. The phrase
table is fitted separately using the same synthetic source. Agreement is
correlated, so this step cannot certify safe release. The verifier can add
a whole phrase even if only one word was ambiguous. Credential rules run
regardless of classifier confidence. These checks require no external API.

Training uses three preprocessing workers and substantially more memory
than inference. The 101,000 training examples include 21,000 generated
variations of four templates. The other 80,000 examples are distinct
validated NVIDIA records. The next 2,000 valid records are used for
calibration only. Runtime dependencies are unchanged.

## V7 compact detector

The compact profile also verifies a bundled [occupational vocabulary](THIRD_PARTY_NOTICES.md#occupational-vocabulary). It uses local context and title boundaries to identify likely job descriptions. The vocabulary requires no network access or additional service. A missing or altered file prevents the compact profile from starting. Keep the file with the Python package on offline hosts.

To rebuild the vocabulary independently on a staging host, use [O*NET 30.0 text data](https://www.onetcenter.org/dl_files/database/db_30_0_text.zip). The training script verifies the input SHA-256 before opening the archive.

```sh
.venv/bin/python -m evaluation.train_roles /path/to/db_30_0_text.zip > /tmp/roles.json
cmp /tmp/roles.json kavach_prerouter/roles.json
```

The assistant reuses the last compact prediction only within one request. Exact copies of submitted user text can use the original context for local verification when the caller has reveal permission. Changed replies are checked independently. A timeout or retention duration on a line by itself may be kept for local-only assistant tasks. Explicit private terms still apply. These rules do not authorize cloud dispatch.

## Optional second pass for the compact assistant

With compact already configured, stage the pinned GLiNER assets separately on a connected machine. Transfer the directory to the gateway before starting it.

```sh
.venv/bin/python -m evaluation.stage_local_ner /path/to/gliner --profile gliner
KAVACH_ASSIST_GLINER_DIR=/path/to/gliner ./kavach-data/assist/kavach serve
```

Both models load locally at startup. The assistant runs GLiNER when compact leaves certain mixed-case strings or short numbers in a payment or authentication context. It combines both sets of spans. This mode needs additional memory and can increase latency. Missing or invalid assets stop startup. Changing modes invalidates pending approvals. Keep human review enabled for free-form cloud requests.
