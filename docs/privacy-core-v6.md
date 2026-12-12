# Kavach V6 sprint results

12 December 2026 · Tested runtime `28f2c35d536189403279a97af99f78c3ba530fef` · V5.3 baseline `e5bcf76b2d035e5dae5d883856151bd64df94bd4`

**Release decision. Keep human review for sensitive free-form cloud requests.** Both fresh comparisons improved. Neither met the 99% full-span target. The additional checks flag specific risks and cannot certify that an arbitrary document is safe to share. Only requests routed through Kavach receive these checks.

## Accuracy on 1,000 new English documents

The compact profile used the same pinned BERT assets in both runs. V6 adds context-dependent phrases learned from the existing NVIDIA training split, financial and personal attribute patterns and wider coverage for credentials, XML, postcodes, geographic coordinates and identifiers. No new evaluation rows were used to train the phrase list. All examples were synthetic and public. Prior exposure during BERT pretraining cannot be ruled out.

| Compact, before → after | NVIDIA Nemotron-PII | AI4Privacy |
| --- | ---: | ---: |
| Records | 500 | 500 |
| Held at preparation | 13 → 13 | 1 → 1 |
| Fully hidden labeled spans | 3,486 → 3,676 of 4,303 | 1,148 → 1,237 of 1,637 |
| Full-span coverage | 81.01% → **85.43%** | 70.13% → **75.57%** |
| Every label protected | 181 → 234 of 487 | 188 → 224 of 499 |
| Exact human echoes | 425 → 429 | 459 → 462 |
| Unannotated characters hidden | 10,417 → 10,658 | 2,016 → 2,048 |

A full span requires every annotated character to be hidden before dispatch. These denominators exclude 114 and 5 labels respectively from preparation holds. The extra outbound check removes no examples from scoring. Exact echo measures restoration of provider input and cannot establish task accuracy. Additional characters hidden outside annotations can represent lost utility.

The NVIDIA run fully covered 42 of 44 API keys, 50 of 51 passwords and 72 of 73 medical record numbers. AI4Privacy still recorded only 19 of 29 passwords and 5 of 12 PINs fully hidden. Occupations and job categories had many misses. Some annotations also cover ordinary country names, currency units and task durations. Treat the results as diagnostics rather than estimates of production risk.

## Automatic review holds

The final cloud guard checks for remaining private identifier fields, suspicious credential assignments, private key headers and numeric fragments touching a placeholder. A suspected value blocks the request with `egress_privacy_hold`. The review test deliberately disabled the first masking pass, verified that the guard stopped the proposal before approval with zero provider calls, then verified that an explicit correction allowed preparation. [How to correct a held request](assistant.md#handling-a-cloud-privacy-hold)

For the offline comparison we also ran the guard on serialized local assistant payloads without contacting a provider. It flagged 7 of 253 incompletely covered NVIDIA records and 9 of 275 incompletely covered AI4Privacy records. It also flagged 4 fully covered records across both sets. **512 incompletely covered records did not trigger this check.** This simulation omits the separate approval and routing controls. It measures one layer and does not establish what would be dispatched.

The previous 40-case regression stayed at 39 complete passes with all 40 private spans hidden and 47 of 48 public facts retained. The nine-case industry replay stayed at 8 passes. The finance example expects protected bid amounts to remain visible. No rubric or disclosure policy was relaxed.

## Live synthetic cloud check

The [V5.3 document probe](privacy-core-v5.3.md#live-cloud-checks) ran again on the V6 runtime through the workspace test proxy, with OpenRouter `meta/muse-ember-1.1:free` pinned to `google-vertex/global`. The payload excluded the original contact, VAT ID, recovery code and filename. The model received the counts 32 and 5 and returned 27. The human received the restored contact. OpenRouter rate-limited the first agent call. Kavach stopped and refused replay. A fresh, separately approved agent request succeeded with the contact still masked. Both successful request receipts matched. This was a synthetic integration check. Provider retention and site acceptance remain independently unverified.

## Reproduction

Use Python 3.12, the [compact assets](local-ner.md) and the [separate training environment](privacy-core-v5.2.md#reproduction). The NVIDIA selection follows the [V5.3 page recipe](privacy-core-v5.3.md#reproduce-the-document-comparison) with 2,000 valid distinct test records instead of 1,500. Use page 3, the fourth group of 500 after excluding exact training and validation matches. Its SHA-256 is `a90e2ee9fa55df5b42bc66f0aee1ff7e13eaf46466e0df48fcb9f2b7ab372d0b`. For [AI4Privacy](https://huggingface.co/datasets/ai4privacy/pii-masking-200k) use dataset viewer pages with offsets 2000 through 2400 in increments of 100, length 100, default config and train split.

```sh
"$work/venv/bin/python" -m evaluation.train_profile_terms "$work" > "$work/terms.py"
cmp "$work/terms.py" kavach_prerouter/_profile_terms.py
bash evaluation/disconnected.sh -m evaluation.english_coverage "$work/page3.json" --assets "$COMPACT"
bash evaluation/disconnected.sh -m evaluation.english_coverage "$work"/ai2*.json --assets "$COMPACT"
bash evaluation/disconnected.sh -m evaluation.compact_latency "$COMPACT"
```

## Warm gateway overhead

The [paired benchmark](../evaluation/compact_latency.py) alternates a real local HTTP gateway with a direct loopback echo. It excludes network latency to the cloud, cloud generation, cold start and concurrent load. Both runtimes ran the same benchmark on the same host. The longer run used `--pairs 300` per input after ten warmup pairs. Both revisions restored all 900 measured echoes exactly.

| Input | V5.3 median | V6 median | V5.3 p95 | V6 p95 |
| --- | ---: | ---: | ---: | ---: |
| 58 characters | 8.45 ms | 8.55 ms | 10.44 ms | 12.39 ms |
| 136 characters | 12.33 ms | 11.47 ms | 14.53 ms | 14.44 ms |
| 288 characters | 17.25 ms | 15.81 ms | 20.62 ms | 19.97 ms |

All three met the 30 ms p95 target in the longer run. Contact overhead increased. An earlier 100-pair run measured 37.14 ms at p95 on the V6 memo and a repeat measured 26.55 ms. These results vary with host scheduling. They do not establish a latency bound for long documents.

The Python suite passed 1,368 tests. A traced subset of 92 tests recorded zero external socket attempts and no unresolved destinations. The live provider test was a separate connected run.
