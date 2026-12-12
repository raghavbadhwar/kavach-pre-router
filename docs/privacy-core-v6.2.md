# Kavach V6.2 evaluation

12 December 2026 · Runtime `9e6e31331c21ddcd2f740abd4608f65c943733e1` · V6 baseline `cd83723daa60c206c1782dc8004c298a874fcb4a`

**The 99% target remains open. Keep sensitive cloud requests under local review.** The compact profile covered 459 more labeled spans and 205 more complete records. It also obscured more text outside the annotations. Three AI4Privacy passwords went entirely unmasked. Never rely on this detector alone to clear a document for external use.

## Paired results

Each measurement uses the same source pages and pinned compact ONNX assets on both revisions. A full span requires every labeled character to be hidden before the outbound check. Partial and missed labels both fail. A preparation hold earns no credit and is reported separately.

| V6 → V6.2 | NVIDIA Nemotron-PII | AI4Privacy |
| --- | ---: | ---: |
| Input records | 500 | 500 |
| Preparation holds | 19 → 19 | 0 → 0 |
| Fully masked spans | 3,622 → 3,890 of 4,160 | 1,148 → 1,339 of 1,525 |
| Full-span coverage | 87.07% → **93.51%** | 75.28% → **87.80%** |
| Extra complete spans needed for 99% | 229 | 171 |
| Records with every label covered | 240 → 331 of 481 | 227 → 341 of 500 |
| Exact local echo restorations | 427 → 439 | 472 → 471 |
| Unannotated characters hidden | 11,057 → 13,864 | 1,588 → 1,895 |

The 19 held NVIDIA records contained 155 annotations outside the scored denominator. V6.2 partially covered 74 NVIDIA and 52 AI4Privacy labels. It completely missed 196 and 134. The shadow outbound guard flagged only 2 of 150 incomplete NVIDIA records and 7 of 159 incomplete AI4Privacy records. It also flagged 13 fully covered records. These offline replays never sent the samples to a cloud model.

On NVIDIA all 34 passwords, 31 PINs, 32 API keys and 67 medical record numbers were covered. Occupations accounted for 155 of 270 failures. AI4Privacy had 67 failures across job area, title and type, and covered 32 of 35 passwords. Prioritize credential misses, then occupation boundaries and ambiguous personal attributes. Use new samples for the next decision.

## How it was measured

A 2 MiB integer classifier adds local token predictions to compact mode alongside contextual profile and financial patterns. It learned from the first 20,000 valid distinct [NVIDIA training records](https://huggingface.co/datasets/nvidia/Nemotron-PII), with 2,000 more for calibration. [Rebuild instructions](local-ner.md#v62-context-detector). Calibration precision and recall describe tokens only.

The NVIDIA evaluation used valid distinct test records 2,001–2,500 in file order after excluding exact matches against 22,500 training rows. [AI4Privacy](https://huggingface.co/datasets/ai4privacy/pii-masking-200k) used default train offsets 2500–2999. These are public synthetic benchmarks, reserved for this comparison. Earlier exposure in pretrained models and similar templates are possible. The aggregate reports include page hashes. The archive omits the source datasets and external ONNX assets.

Run the following from the extracted `kavach` directory. Exit code 1 means at least one dataset fell short. The check compares hashes and aggregate denominators. It cannot verify per-row alignment from aggregates alone.

```sh
python -m evaluation.coverage_gate \
  --pair ../evidence/base-nv.json ../evidence/new-nv.json \
  --pair ../evidence/base-ai.json ../evidence/new-ai.json
```

## Request and response checks

The 40-case development challenge covered all 40 private values, retained 47 of 48 public facts and restored 40 exact echoes. One public destination was obscured, leaving 39 complete passes. The separate nine-case industry replay passed eight. A finance case hid amounts required for arithmetic. All three expected holds were enforced and six dispatches restored exactly. Echo restoration alone cannot prove the provider saw enough information to answer.

Two separate connected probes used a synthetic document with an email, VAT identifier, recovery code and two box counts. The approved masked payload went through a test HTTPS proxy to OpenRouter with `meta/muse-ember-1.1:free` pinned to `google-vertex/global`, zero data retention requested and fallback disabled. Both returned 27 for 32 minus 5. The reveal-authorized human received the original email locally. The submit-only agent received the placeholder. Both receipts matched and both duplicate dispatches returned HTTP 409. This exercises a narrow path and provides no general guarantee of provider behavior.

## Warm gateway overhead

The paired local HTTP test ran 300 pairs per input for each revision, excluding cloud generation, external network time and startup. Both revisions restored all 900 measured echoes. All three V6.2 p95 measurements were below 30 ms. Median overhead increased by 0.93–1.45 ms. These short inputs do not establish a bound for long documents or concurrent use.

| Input length | V6 median | V6.2 median | V6 p95 | V6.2 p95 |
| --- | ---: | ---: | ---: | ---: |
| 58 characters | 8.21 ms | 9.14 ms | 11.68 ms | 13.24 ms |
| 136 characters | 11.68 ms | 12.85 ms | 17.09 ms | 16.01 ms |
| 288 characters | 16.09 ms | 17.54 ms | 23.90 ms | 21.34 ms |

The runtime suite passed 1,409 tests across three shards. The subsequent evaluation-only change passed two gate tests. The MaskFlow smoke test and standalone gateway demo passed. No production deployment or site acceptance was performed.
