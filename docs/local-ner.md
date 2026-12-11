# Optional offline English NER

The optional detector adds person, organization and location labels to the assistant’s existing rules. It ignores the MISC label. A detected wordpiece expands to the full word or handle before masking. Model output depends on context and may contain false positives and false negatives. Keep existing deterministic privacy checks in force and evaluate on representative material before enabling it.

Use `./setup-kavach.sh --with-ner` to install the optional dependencies and stage the model online. Use `--ner-assets DIR` for files already on disk. For manual Python 3.12 setup, run the following while online.

```sh
.venv/bin/python -m pip install --require-hashes -r evaluation/local-ner-requirements.lock
.venv/bin/python evaluation/stage_local_ner.py /path/to/local-ner
KAVACH_TEST_NER_DIR=/path/to/local-ner .venv/bin/python -m pytest -q tests/test_local_ner.py
```

The lock is generated with `uv pip compile evaluation/local-ner-requirements.in --constraint requirements.lock --python-version 3.12 --universal --generate-hashes -o evaluation/local-ner-requirements.lock`. It constrains packages also present in the main lock. The staging script downloads only the two fixed artifacts, validates their hashes and writes them to the specified directory. Retain them for offline deployment. Runtime uses no model hub or network and executes no remote Python code. The loader verifies both assets again and fails closed when an asset is missing, altered or unusable.

`load_ner(directory)` returns a callable that accepts text and returns half-open Python character spans. Inputs are bounded to 65,536 characters and 8,192 tokens. Inference uses 510-token windows with 64-token overlap. Over-limit inputs, malformed output and inference errors raise `GatewayError(422, "local_ner_unavailable")`. Callers must hold the request on this error, and combine returned spans with their existing privacy rules. The assistant runs the detector on incoming text and generated content when `KAVACH_ASSIST_NER_DIR` points to the staged directory. The managed launcher sets this on serve. Set `ner` to true in the policy to require the directory even when the environment variable is missing. Model inference is CPU-bound and the model file is approximately 109 MB.

## Provenance and notices

- Model: [Xenova/bert-base-NER](https://huggingface.co/Xenova/bert-base-NER), quantized ONNX at revision `8e892123e8b7c2c0c2bd1dcb598b7d244c4e53aa`; based on [dslim/bert-base-NER](https://huggingface.co/dslim/bert-base-NER). Model card declares MIT. Model SHA-256: `caaee70a5518ec7f9e46e5308fcc9263a8c227703a9ce46cf61c69a552349648`; tokenizer SHA-256: `343989712a36cd8b253efeaf8baf6a08b9d2583f78e395e83832e8ee9f8d8ee1`.
- Direct runtime packages: ONNX Runtime 1.22.1 (MIT) and Hugging Face Tokenizers 0.21.4 (Apache-2.0). The separate lock records exact versions and hashes of all transitive packages. Applicable transitive licenses include MIT, Apache-2.0, BSD, MPL-2.0, Zlib and CC0; consult the installed distributions' license files when redistributing them.
