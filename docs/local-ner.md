# Optional offline English NER

Choose one primary detector. All three run locally with pinned weights and tokenizers. Deterministic checks remain active. Benchmark the intended document types before enabling cloud use.

| Policy `ner_profile` | Installer flag | What the detector adds |
| --- | --- | --- |
| `compact` | `--with-compact-ner` | Small BERT, [digit-bearing identifiers](privacy-core-v5.2.md) and [contextual attributes](#v8-compact-detector) |
| `compact` | `--with-hybrid-ner` | Compact plus a selective GLiNER check on suspicious residual text |
| `gliner` | `--with-gliner` | GLiNER small INT8 with 26 English labels and overlapping span windows |
| `standard` | `--with-ner` | Original person, organization and location model |

Use `--ner-assets DIR` to point to a previously staged directory. A configured directory enables detection. Set the optional profile in the private policy to enforce that model. Setup retains the configured directory across credential renewal. For an offline target, prepare the wheels and assets on a connected staging host and follow [the transfer procedure](../evaluation/qualification/offline-operator.md).

Manual example for the compact profile on a connected staging host.

```sh
.venv/bin/python -m pip install --require-hashes -r evaluation/local-ner-requirements.lock
.venv/bin/python -m evaluation.stage_local_ner /path/to/local-ner --profile compact
KAVACH_TEST_COMPACT_DIR=/path/to/local-ner .venv/bin/python -m pytest -q tests/test_v8_window.py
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

The compact profile expands a losslessly compressed 2 MiB classifier from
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

V8 stores the same weights with zlib level 9. The shipped archive has SHA-256
`7ef5bfe9b4457e95f785e103f1b4f93660da464e7aee4336185d0fa41bb2676f`.
The decompressed weights retain the V6.3 SHA-256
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

By default the assistant reuses the last compact prediction only within one request. V8 also supports [optional short-lived input reuse](assistant.md#speed-up-repeated-history) for repeated history under one credential. Exact copies of submitted user text can use the original context for local verification when the caller has reveal permission. Changed replies are checked independently. A timeout or retention duration on a line by itself may be kept for local-only assistant tasks. Explicit private terms still apply. These rules do not authorize cloud dispatch.

## V8 compact detector

The [window classifier](../kavach_prerouter/window_tagger.py) uses up to eight tokens on either side of each English word. It adds evidence about people, dates, places, identifiers and attributes such as employment. Its scores do not establish that disclosure is safe. Short commands, small counts, durations and gaps around hidden terms require stronger evidence. The independent format and policy checks still run. Review the actual text, especially unfamiliar terms or unusual layouts.

The three bundled files `context.bin`, `roles.json` and `window.npz` total 1,434,268 bytes. The previous two took 2,200,129 bytes. Most of the saving comes from zlib compression of the context table. These are extracted file sizes. A compressed source ZIP grows and memory use can increase because inference expands the weights. External ONNX models are separate. The compact policy digest includes all three bundled hashes. Resubmit pending reviews after upgrading.

### Reproduce the classifier

Use the [pinned NVIDIA training file and feature environment](privacy-core-v5.2.md) in `$work` and the O*NET archive from the V7 section. Keep the generated features private. The training scripts store token IDs and labels, which can still contain information about the training inputs. Stage the CPU wheels on Linux x86-64 with CPython 3.12. The commands below run both data preparation and training without external connectivity.

```sh
uv venv --python 3.12 "$work/fit"
uv pip sync --python "$work/fit/bin/python" --require-hashes evaluation/window-training.lock
KAVACH_LAB_PYTHON="$work/venv/bin/python" bash evaluation/disconnected.sh \
  -m evaluation.window_samples "$work" /path/to/db_30_0_text.zip "$work/window"
KAVACH_LAB_PYTHON="$work/fit/bin/python" bash evaluation/disconnected.sh \
  -m evaluation.train_window "$work/window" --epochs 4
cmp "$work/window/window-4.npz" kavach_prerouter/window.npz
```

The first 80,000 valid distinct NVIDIA training texts contribute to training. The next 5,000 are a separate calibration sample. The 166,800 training rows include 4,200 occupation variations, 37,600 contrast examples and 45,000 operational examples. Generated examples can repeat. The training file has 16,980,322 feature rows and the calibration file has 1,019,012. No release pages enter this pipeline.

The trainer runs on one CPU thread with seed 132. It exports signed 8-bit matrices and floating-point scales and biases. We chose epoch four after checking coverage, preservation of operational terms and masking outside labels on development pages. The earlier networks and these controls are development evidence only. Recheck on a new platform. Floating point math and compression can vary.

The expected SHA-256 of `window.npz` is `515318fbb0714eed368dea481f6ec2fff069c0bcef8952bbe4660022e487dcc8`. See the [dataset and training notices](THIRD_PARTY_NOTICES.md#v8-compact-window-classifier).

## Optional second pass for the compact assistant

For a new connected installation run `./setup-kavach.sh --with-hybrid-ner`. For staged assets use `./setup-kavach.sh --ner-assets /path/to/compact --gliner-assets /path/to/gliner`. Include `--no-install` only with dependencies already installed. Setup checks both pairs and retains them across credential rotation. The required primary policy profile remains `compact`.

With compact already configured, stage the pinned GLiNER assets separately on a connected machine. Transfer the directory to the gateway before starting it.

```sh
.venv/bin/python -m evaluation.stage_local_ner /path/to/gliner --profile gliner
KAVACH_ASSIST_GLINER_DIR=/path/to/gliner ./kavach-data/assist/kavach serve
```

Both models load locally at startup. For each input, the compact detector checks for certain mixed-case strings and for short numbers in a payment or authentication context. It tests what remains visible both before and after the window classifier adds spans. Either stage can trigger one GLiNER pass on the original input. The assistant combines the final compact spans and any GLiNER spans. This keeps a new prediction from hiding the reason for a second check elsewhere in the document. This mode needs additional memory and can increase latency. Missing or invalid assets stop startup. Changing modes invalidates pending approvals. Keep human review enabled for free-form cloud requests.
