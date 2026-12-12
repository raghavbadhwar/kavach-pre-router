# Kavach V5.2 evaluation

12 December 2026 · Tested runtime `261d178201b671e4f27cd2de0c39cee1926cf179` · Baseline `7f828ced14dcc22715db0bee6e4ee4e9db91beb0`

**Use compact for a supervised pilot. Keep human review for free-form cloud traffic.** The specialized model improved coverage on the source dataset. An independent set of 40 agent-authored examples showed no improvement in complete passes. Both tests still contain unmasked sensitive values at the local preparation stage.

## What changed

- Compact now combines BERT and deterministic rules with a small supervised classifier for digit-bearing identifiers. The classifier can only add protection. It uses token shape and nearby field cues. Its 54 decision nodes ship with the code, with no new inference packages or network service.
- English scheduling instructions can retain an isolated shift or maintenance duration. Wider predictions, private terms and explicit protection still apply.
- GLiNER uses up to two intra-op CPU threads when affinity permits. Label prompts, model hashes, token windows and thresholds are unchanged. Hosts with CPU quotas should benchmark concurrent requests before enabling this profile.

## NVIDIA test split

[Nemotron-PII](https://huggingface.co/datasets/nvidia/Nemotron-PII) is English synthetic data with automatically generated annotations. The pinned Parquet files each contained 100,000 rows despite a different split size in the card. We selected the first valid distinct texts in file order and excluded exact matches across the selected sets. Similar templates and pretrained model exposure remain possible.

The evaluation used the same 500 test records in each run. Both held 22 records containing 180 labels. Counts below cover the remaining 478 documents and 3,803 labels. Fully covered means every annotated character was masked before dispatch. This measures the local assistant with an encrypted vault, without a live provider.

| Compact profile | V5.1 | V5.2 |
| --- | ---: | ---: |
| Fully covered labels | 2,857 (75.1%) | 2,986 (78.5%) |
| Partially covered labels | 144 | 124 |
| Missed labels | 802 | 693 |
| Documents with every label covered | 110 | 151 |
| Exact human echoes | 436 | 440 |
| Hidden characters outside annotations | 8,991 | 8,999 |

Biometric identifiers improved from 2 to 32 of 48, customer IDs from 45 to 74 of 84, and certificate or license numbers from 8 to 28 of 36. Only 4 of 9 API keys were completely hidden by this masking stage. Never paste production credentials into a cloud agent. An outbound guard or reviewer might block a miss, but this study gives no guarantee.

## Separate challenge and business utility

An agent froze [40 synthetic examples](../evaluation/independent_v52.json) before seeing the candidate. It shared prior project context. No normalized full-text matches were found in the selected NVIDIA records. All 40 cases were processed by each profile. A pass requires complete masking, retained public facts and exact authorized restoration.

| Profile | Full private spans / 40 | Public facts kept / 48 | Exact echoes / 40 | Complete passes / 40 |
| --- | ---: | ---: | ---: | ---: |
| Rules | 31 | 48 | 39 | 30 |
| Compact | 36 | 47 | 39 | 34 |
| GLiNER | 39 | 35 | 31 | 23 |

Both revisions had identical totals above. Compact converted one complete miss into a partial match. This challenge is now public and should serve as a regression test. Independent site qualification still requires a separate operator and sealed data.

On the nine existing industry cases GLiNER improved from 7 to 8 passes. Compact stayed at 8 and rules at 7. GLiNER retained none of six neutral controls. The finance case expects disclosure of protected bid amounts. The scoring rubric and currency protection remain unchanged.

## Reproduction

Use a separate Python 3.12 environment for training. The pinned inputs are [credited here](THIRD_PARTY_NOTICES.md#compact-identifier-model). From the repository root on a connected staging host run

```sh
set -eu
work=$(mktemp -d)
uv venv --python 3.12 "$work/venv"
uv pip sync --python "$work/venv/bin/python" --require-hashes evaluation/identifier-training.lock
rev=b70ffaf5ff39e079776134c5bf4381f00a9fd1ed
for split in train test; do
  curl -fsSL "https://huggingface.co/datasets/nvidia/Nemotron-PII/resolve/$rev/data/$split-00000-of-00001.parquet" -o "$work/$split.parquet"
done
"$work/venv/bin/python" -m evaluation.train_identifiers "$work" "$work/rebuilt"
cmp "$work/rebuilt/_identifier_weights.py" kavach_prerouter/_identifier_weights.py
```

The training job verifies SHA-256 before parsing. It trained on 127,105 candidates in 20,000 records and validated on 12,958 candidates in another 2,000. Of 3,272 selected candidates, 3,262 lay fully inside a private span. The validation set had 9,597 positive candidates. This high-precision setting intentionally abstains often and cannot replace other detectors. Rebuilding reproduced both the decision tree and the evaluation page byte for byte.

With the ordinary Kavach environment and [local assets](local-ner.md), set COMPACT and GLINER to the two staged directories. Use the same evaluation page on both revisions. The last command exits nonzero for the outstanding finance case.

```sh
.venv/bin/python -m evaluation.english_coverage "$work/rebuilt/test.json" --assets "$COMPACT"
bash evaluation/disconnected.sh -m evaluation.independent_v52 --assets "$COMPACT"
bash evaluation/disconnected.sh -m evaluation.independent_v52 --assets "$GLINER"
KAVACH_ASSIST_NER_DIR="$COMPACT" .venv/bin/python -m evaluation.assist_replay
```

## Cross-dataset check and speed

After freezing the runtime we also compared compact on [AI4Privacy rows 1600–1699](https://datasets-server.huggingface.co/rows?dataset=ai4privacy%2Fpii-masking-200k&config=default&split=train&offset=1600&length=100). Both revisions fully covered 219 of 310 labels and 40 of 100 records, returned 93 exact echoes and hid 422 unannotated characters. There were no holds. No cross-dataset gain was demonstrated.

On [100 English development records](gliner-v5.md), alternating serial and two-thread GLiNER inference gave identical spans for every record. Median time fell from 82.37 to 59.36 ms and p95 from 139.41 to 93.52 ms. Timings exclude gateway processing, model startup and cloud inference. Run on a host with at least two available CPUs using the rows 100–199 page linked in the GLiNER report.

```sh
bash evaluation/disconnected.sh -m evaluation.gliner_threads "$GLINER" page-100.json
```

## Verification boundary

Python 3.12 passed 1,280 tests across three shards. The local Qwen replay restored the fictional contact for the CLI, kept the MCP answer masked and found no raw contact in logs. Its trace showed no non-loopback attempts or unresolved destinations. The [two-route provider matrix](provider-matrix.md) used simulated transports. The workspace had no configured OpenRouter key for live acceptance. No production merge, deployment or independent operator certification took place.
