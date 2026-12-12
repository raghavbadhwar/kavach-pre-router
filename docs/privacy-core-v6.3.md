# Kavach V6.3 accuracy sprint

12 December 2026 · Tested runtime `b4da03caf36414f3251468c9d5fafcd5d8c0325e` · Baseline `01e435b7eea6e5de81105946fbe8ecc252943f88` · Evaluation follow-up `36c4ae9`

**Decision — hold the production release.** V6.3 covered 80 additional spans and 43 additional whole records across 2,000 public synthetic English documents. It hid 490 fewer characters outside annotations. Neither dataset reached 99% coverage or 99% exact echo restoration. A fresh AI4Privacy sample lost one previously protected PIN by count. Continue local review, supply known private values explicitly and withhold sensitive material from external providers if the masked request cannot be verified.

## Results on the final 1,000 records

The last two samples were selected after the final runtime commit. Both revisions processed identical inputs with the same compact ONNX assets.

| V6.2 → V6.3 | NVIDIA Nemotron-PII | AI4Privacy |
| --- | ---: | ---: |
| Full-span coverage | 95.02% → **95.89%** | 89.16% → **89.22%** |
| Fully protected spans | 3,703 → 3,737 of 3,897 | 1,390 → 1,391 of 1,559 |
| Records with all spans hidden | 368 → 385 of 479 | 352 → 352 of 500 |
| Exact authorized echoes | 447 → 451 of 479 | 478 → 475 of 500 |
| Preparation holds | 21 → 21 | 0 → 0 |
| Unannotated characters hidden | 13,155 → 12,915 | 1,789 → 1,716 |

NVIDIA had 160 labels on held records. Among scored credentials, only 32 of 38 passwords and 14 of 23 HTTP cookies were fully hidden. AI4Privacy covered all 21 passwords, 7 of 9 PINs and 10 of 14 card verification codes. The shadow outbound guard flagged only 2 of 94 incompletely covered NVIDIA records and 4 of 148 incomplete AI4Privacy records. None of these documents were sent to a cloud model.

## Earlier 1,000 records

The first sample was reserved before development. Scores were inspected after the first runtime freeze and repeated on the final code. The credential fixes used the separate synthetic challenges.

| V6.2 → V6.3 | NVIDIA Nemotron-PII | AI4Privacy |
| --- | ---: | ---: |
| Full-span coverage | 93.71% → 94.73% | 88.53% → 88.97% |
| Fully protected spans | 3,485 → 3,523 of 3,719 | 1,381 → 1,388 of 1,560 |
| Records with all spans hidden | 338 → 361 of 478 | 347 → 350 of 500 |
| Exact authorized echoes | 435 → 441 of 478 | 467 → 472 of 500 |
| Preparation holds | 22 → 22 | 0 → 0 |
| Unannotated characters hidden | 11,883 → 11,752 | 2,074 → 2,028 |

NVIDIA had 169 held labels. For both rounds every character of a scored source span must be masked before the outbound guard. Holds are listed separately and receive no credit. Echo checks test restoration of unchanged masked input. They do not measure general answer quality. Extra hidden text can represent lost task utility.

The [NVIDIA](https://huggingface.co/datasets/nvidia/Nemotron-PII) test pages use the next two groups of 500 valid distinct examples after excluding the first 82,000 valid training records and 2,500 earlier test examples. [AI4Privacy](https://huggingface.co/datasets/ai4privacy/pii-masking-200k) uses the default train split at offsets 3000–3499 and 3500–3999. All 2,000 evaluation texts were distinct across these samples. Public synthetic data can contain ambiguous annotations and templates seen in pretraining. Page hashes accompany the aggregate reports.

## Changes and verification

The [local classifier](local-ner.md#v63-context-detector) trained on 80,000 validated records plus 21,000 generated variants. A separately fitted phrase table checks uncertain word predictions. Both share training data. Credential rules run independently of model confidence. Procurement calculations can retain explicitly formatted base and bid operands in a local-only assistant task. Cloud permissions remain unchanged.

| Synthetic credential regression | First blind run | Final rerun | Public facts retained | Exact echoes |
| --- | ---: | ---: | ---: | ---: |
| Original at `f6ef971` | 115/120 | 120/120 | 132/133 | 132/132 |
| Alternate at `bbd601b` | 112/120 | 120/120 | 124/132 | 131/132 |

The first run exposed values before labels, parenthesized passwords and curly-quoted passphrases. The second exposed dash-delimited fields, unquoted phrases and verification codes separated from their labels. The fixes used these failures, so 240/240 is a regression result. Each suite contains 12 additional controls. The nine-case industry replay passed, including the previously failed procurement calculation. Five of six neutral controls were still masked. The development challenge retained 47 of 48 public facts and restored 40 of 40 echoes.

On the live synthetic OpenRouter probe, the free model `meta/muse-ember-1.1:free` was pinned to `google-vertex/global` with fallback disabled and zero data retention requested. A test HTTPS proxy carried the approved masked payload. The provider rate-limited the first human request (429). A separately approved retry restored the email locally. The submit-only agent received a placeholder. Both successful answers returned 27 for 32 minus 5, both receipts matched, and duplicate attempts returned 409.

## Warm gateway overhead

300 pairs per input compared local gateway HTTP requests with direct loopback echoes. Both revisions restored all 900 measured echoes. The two shorter inputs slowed down. All three V6.3 p95 measurements stayed below 30 ms. Cold starts, long documents, concurrency, external network time and provider generation are outside this benchmark.

| Characters | V6.2 median | V6.3 median | V6.2 p95 | V6.3 p95 |
| --- | ---: | ---: | ---: | ---: |
| 58 | 9.00 ms | 10.30 ms | 12.39 ms | 17.44 ms |
| 136 | 13.12 ms | 15.31 ms | 17.52 ms | 20.55 ms |
| 288 | 19.55 ms | 18.38 ms | 27.65 ms | 25.19 ms |

## Recheck the archive

The runtime passed 1,447 tests, the MaskFlow smoke test and the standalone demo. The evaluation-only follow-up passed its gate test. From the extracted `kavach` directory run the following command against the supplied aggregate reports.

```sh
python -m evaluation.accuracy_sprint ../evidence
```

Exit code 1 records failing release criteria. The checker tests full-span coverage and exact echo rates separately on each page group. Credential checks include annotated passwords, PINs, API keys, HTTP cookies and card verification codes. The source archive excludes external model assets, raw benchmark pages and credentials. Production deployment and site acceptance remain pending.
