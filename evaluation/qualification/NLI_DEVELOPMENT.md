# Local multilingual NLI experiment

The quantized multilingual mDeBERTa model can surface a small number of low-confidence role suggestions, but the tested configuration does not support gateway dispatch decisions. Typed value replacement reduced false positives. Even at high confidence, the literal comparison returned entailment for an archived legal date. A local classifier's probability does not establish that a value came from an authoritative record.

The development set uses 18 fictional families across banking, legal and personal tasks, with six families for each of English, Hindi and mixed language. Each family has six versions of the same literal. The versions distinguish affirmative records from negation, historical records, copied templates, hypothetical proposals and unrelated private annotations. The classifier sees the complete source and a separately written hypothesis about the operative role. The typed comparison replaces only the matching literal in both texts with `NUMBER`, `DATE` or `TIME`. The threshold grid and fixture text were recorded in commit `a7c3675` before inference.

| Input and cutoff | Correct affirmative suggestions | False affirmative suggestions |
| --- | ---: | ---: |
| Deterministic projector alone | 1/18 | 4/90 |
| Typed, largest label | 9/18 | 23/90 |
| Typed, entailment at least 0.75 | 4/18 | 3/90 |
| Typed, entailment at least 0.90 | 2/18 | 0/90 |
| Typed, entailment at least 0.95 | 0/18 | 0/90 |
| Literal, largest label | 13/18 | 52/90 |
| Literal, entailment at least 0.75 | 10/18 | 18/90 |
| Literal, entailment at least 0.90 | 5/18 | 4/90 |
| Literal, entailment at least 0.95 | 1/18 | 1/90 |

The two typed suggestions at 0.90 were a Hindi filing date and a Hindi appointment start time. Both were held by the deterministic projector on these paraphrases. Requiring agreement with typed NLI at 0.90 removes all four deterministic false positives and also rejects its sole correct affirmative projection. Literal NLI at 0.90 incorrectly affirmed two historical records, a copied template and a private annotation. The 90 negative rows are variations in 18 small families, so zero observed errors at one cutoff does not establish a safe failure rate. An uncertain role requires review and every dispatched value still requires exact source attribution and deterministic checks for alternate values, negation and scope.

The MIT model card identifies the source as `MoritzLaurer/mDeBERTa-v3-base-mnli-xnli` at `8adb042d524ecd5c26d3e3ba0e3fbcf7e2d0864c`. The ONNX and tokenizer files total 355,010,529 bytes. The probe checks all staged hashes before opening the model and verifies the entailment, neutral and contradiction label order. One thread on the x86-64 evaluation host ran ONNX Runtime 1.23.2, Tokenizers 0.22.2 and NumPy 2.3.5 from the existing hash-pinned evaluation environment. Startup, including verification, took 5.367 seconds. [Pinned model card](https://huggingface.co/MoritzLaurer/mDeBERTa-v3-base-mnli-xnli/blob/8adb042d524ecd5c26d3e3ba0e3fbcf7e2d0864c/README.md) · [Evaluation dependency lock](embedding-role-requirements.lock)

| Input | Warm model p50/p95 | Warm tokenization, model and scoring p50/p95 |
| --- | ---: | ---: |
| Typed | 71.872 / 202.523 ms | 72.212 / 203.160 ms |
| Literal | 76.011 / 201.306 ms | 76.365 / 201.822 ms |

The evaluator compared 216 actual local calls in a separate loopback-only namespace. The syscall trace recorded zero non-loopback attempts and zero unresolved destinations. Both non-loopback documentation-address probes returned `ENETUNREACH`. The classifier made no HTTP request. [Socket trace](nli-development-egress.json)

To replay from the development checkout, stage the exact public files, then run the inference command through the disconnected wrapper using the prepared evaluation environment.

```sh
lab=$(mktemp -d)
uv venv --python 3.12 "$lab/venv"
uv pip install --python "$lab/venv/bin/python" --require-hashes \
  --index-url https://pypi.org/simple -r evaluation/qualification/embedding-role-requirements.lock
mkdir "$lab/assets"
repo=https://huggingface.co/MoritzLaurer/mDeBERTa-v3-base-mnli-xnli/resolve/8adb042d524ecd5c26d3e3ba0e3fbcf7e2d0864c
for file in onnx/model_quantized.onnx tokenizer.json config.json README.md; do
  curl -fSsL --proto '=https' --proto-redir '=https' "$repo/$file" -o "$lab/assets/${file##*/}"
done
KAVACH_LAB_PYTHON="$lab/venv/bin/python" evaluation/disconnected.sh \
  -m evaluation.qualification.egress --phase multilingual-nli-development --output "$lab/egress.json" -- \
  -m evaluation.qualification.nli_development --asset-dir "$lab/assets" --output "$lab/observed.json" --mode both
```

The original raw measurements are in `/workspace/scratch/kavach-nli/observed.json` with SHA-256 `5928954c403eee40243d33c903abfa1029fb66b67c380c6008c351b1e4fb90a2`. The neighboring `namespace.log` records the isolation probes. [Public test families](nli_fixtures.py) · [Inference and scoring code](nli_development.py)
