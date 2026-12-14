# Kavach V8 evaluation

14 December 2026 · English · CPU · Linux x86-64 · Python 3.12.14

**Use this build for local evaluation and supervised trials. Keep unrestricted free-form cloud dispatch disabled.** The hybrid profile hid every labeled value in 1,690 of 2,000 new synthetic documents. It held 50 before preview. Another 260 previews still contained at least one partial or missed value. Six of the 398 labeled credentials in previews were incompletely protected.

| Revision | Git commit |
| --- | --- |
| V7.1 comparison | `7ad8689025bb1683bd34f81510c44c1796b3faa5` |
| Original V8 test | `73cb91b1da89301c671d313abd8c571515f22ac7` |
| Confirmation before repair | `02272ff12253308e2350eb4138459a8e3026ff9b` |
| V8 runtime measured below | `bd10a03450bef5263db1da22154b2192f871ccf7` |

[Plan and thresholds](superpowers/plans/2026-12-14-kavach-v8.md) · [Install](../README.md#try-the-assistant) · [Detector training](local-ner.md) · [Reproduce](#reproduce-the-evaluation)

## Choose the least disclosure that still answers the question

| Task | Route | What to check |
| --- | --- | --- |
| Routine correspondence | [Private drafts](private-drafts.md) | Use built-in wording or request two public sentences once, then insert names and figures locally. Inspect the wording before reuse. |
| A total, deadline or end time | [High-assurance task](offline-privacy-operations.md#verify-amounts-and-dates) | The input must match the signed task. A local document summary needs no model. Check the source fields. |
| Repeated forms | [Private fields](assistant.md#protect-values-by-field-name) | Specify field names. Confirm that both the body and any repeat in the prompt are masked. |
| Spreadsheets | [Selective CSV review](assistant.md#choose-which-csv-columns-can-be-reviewed) | Omit unused columns before upload. Identify private columns explicitly. |
| Open-ended English text | [Local assistant](assistant.md#run-locally) or [independent review](assistant.md#review-a-free-form-openrouter-request) | Inspect the exact cloud JSON, destination and context. Decline if still sensitive. Check the answer's facts locally. |
| Agent and application integrations | [MCP](agent-setup.md), [JSON Lines](assistant.md#repeated-requests-from-a-script) or [SDK](connect.md) | Keep agents submit-only. Their own chat and network traffic can bypass Kavach. |

Pending assistant reviews must be resubmitted after the masking policy changes. Re-running setup preserves existing policies. New managed local installs enable shorter typed references. Those references give the local model an inferred category and can be wrong. This setting does not alter the OpenRouter request or give agents reveal permission.

## Did the model do the right job?

- **Drafts.** The installed CLI and the pinned local Qwen2.5-0.5B model produced 300 correct records across three 100-record batches. The provider saw only one public request per style. Reusing wording produced identical results for JSON and CSV with zero additional requests. Repeating the same cases with both detector profiles gave the same result. These tests cover field fidelity, calculations and rendering. They do not grade prose quality. OpenRouter policy, request matching and signed receipt tests used a simulated provider.
- **Calculations.** Direct Qwen smoke prompts answered 0/3 correctly even though the model started successfully. In a separate test with canonical task fields, the scoped gateway returned 9/9 correct answers, including a leap day and year boundary. The verifier corrected eight replies and confirmed one. The local document endpoint returned the same nine answers without inference. Provider captures contained only the allowed facts. The three CLI examples also matched exactly. These test designs use different prompts and expectations. Ordinary `ask` requests do not have this arithmetic guarantee.
- **Contact attribution.** With the same local model, compact detector and prompts, opaque references yielded 6/36 exact answers with 11 holds. Typed local references yielded 28/36 exact answers with no holds. Both orders were correct for 11/18 pairs, up from 0/18. The amount comparison still scored just 2/6. The 36 requests use 12 prompts over three rounds. Earlier development runs gave 27–30 typed successes. Reference IDs vary. Neither result predicts cloud quality.
- **Organizational fields.** Six fictional sectors, 24 field names, four formats and four reused values gave 96 cases. A second occurrence appeared in the prompt. With `private_fields` all 96 protected both occurrences and retained the public quantity. The rules-only route returned 96/96 exact replies. Both neural profiles returned 95/96 because a reply check hid a public CSV header, `care_pathway`. The strict configured-field test therefore exits 1 on those profiles. With no field configuration on V8, compact and hybrid each returned 60 exact replies. V7.1 returned 61. Rules alone without configuration protected the body in only one case.
- **Changed replies.** All 20 authorized human replies restored and 20 agent replies stayed masked. All four malformed or unissued references were rejected. This checks controlled rewrites with a simulated provider. A model can choose the wrong valid reference.
- **Collateral masking.** In three focused credential suites, all 360 intended private values were hidden and 396 echoes restored. Four of 397 public controls were also hidden. The separate 40-case suite passed 39 cases. The nine industry scenarios retained 8/8 required facts but masked five of six neutral controls. Focused tests cannot replace document-level measurements.

## Did automatic masking protect the whole document?

[The harness](../evaluation/review_coverage.py) processes one English text at a time with scoped test credentials and a temporary vault. It builds the actual OpenRouter proposal and checks its serialized user message against the mask. It counts a label as protected only when every source character is hidden. The echo check restores the unchanged proposal locally. No approval, live provider, durable review queue or model generation occurs in this large replay.

**Denominators matter.** A hold prevents a preview and leaves the task unfinished. We count it separately. Whole-preview and span rates exclude holds. The character metric measures extra text hidden outside labels. Some unannotated text may be private, so this is a utility proxy. It does not measure semantic inference or re-identification.

### New 2,000-document audit

| Metric | V7.1 hybrid | V8 compact | V8 hybrid |
| --- | ---: | ---: | ---: |
| Fully protected / all inputs | 1,521 / 2,000 | 1,683 / 2,000 | 1,690 / 2,000 |
| Previews with all labeled values hidden | 78.73% | 86.35% | 86.67% |
| Incomplete previews | 411 | 266 | 260 |
| Held before preview | 68 | 51 | 50 |
| Fully hidden labels | 10,459 / 11,054 | 10,807 / 11,195 | 10,817 / 11,197 |
| Fully hidden label rate | 94.62% | 96.53% | 96.61% |
| Incomplete credential labels | 7 / 391 | 8 / 398 | 6 / 398 |
| Unlabeled characters hidden | 3.37% | 3.75% | 3.85% |
| Exact authorized echoes | 1,932 / 1,932 | 1,949 / 1,949 | 1,950 / 1,950 |

On the **same 1,932 previewed documents** in both hybrid versions, complete protection rose from 1,521 to 1,672. Another 18 previously held documents were fully protected in V8. Of the 380 remaining incomplete labels, 124 were partial and 256 missed entirely. The largest counts were occupations (104), times (49) and job areas (40). These can overlap with useful context. Review critical credentials first.

| Source in new audit | Profile | Held / 1,000 | Complete / previewed | Labels hidden | Credential gaps | Other characters hidden |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| AI4Privacy | Compact | 22 | 818 / 978 | 93.99% | 6 / 108 | 4.18% |
| AI4Privacy | Hybrid | 22 | 823 / 978 | 94.19% | 4 / 108 | 4.35% |
| NVIDIA | Compact | 29 | 865 / 971 | 97.50% | 2 / 290 | 3.68% |
| NVIDIA | Hybrid | 28 | 867 / 972 | 97.52% | 2 / 290 | 3.76% |

The audit pages were locked at `bf15d25` before the final repair. The 2,000 texts had zero exact matches against the checked 100,000 training rows, 21,000 distinct augmentation texts, 10,000 earlier AI4Privacy rows or 9,900 earlier NVIDIA texts. Related templates and near duplicates can still exist. These public synthetic examples are not an independent site acceptance set.

### All three comparison rounds

Each row compares V7.1 with the **same final V8 runtime** on the named set. These are replays. The earlier rounds influenced the implementation. Do not treat the combined 8,000 records as an untouched test.

| Set | Profile | V7.1 complete / previewed | V8 complete / previewed | V8 labels hidden | V8 credential gaps | V8 extra text hidden |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Original 2,000 | Compact | 1,522 / 1,930 | 1,691 / 1,950 | 97.13% | 6 / 349 | 3.80% |
| Original 2,000 | Hybrid | 1,529 / 1,930 | 1,693 / 1,949 | 97.18% | 3 / 348 | 3.92% |
| Confirmation 4,000 | Compact | 3,025 / 3,860 | 3,339 / 3,908 | 96.67% | 18 / 687 | 3.93% |
| Confirmation 4,000 | Hybrid | 3,046 / 3,862 | 3,356 / 3,909 | 96.76% | 12 / 687 | 4.07% |
| New 2,000 | Compact | 1,512 / 1,931 | 1,683 / 1,949 | 96.53% | 8 / 398 | 3.75% |
| New 2,000 | Hybrid | 1,521 / 1,932 | 1,690 / 1,950 | 96.61% | 6 / 398 | 3.85% |

Across the three rounds, hybrid returned 6,739 fully covered previews versus 6,096 in V7.1, with 192 holds and 1,069 incomplete previews. On shared previews neither profile lost a previously fully hidden label. Neither profile lost a previously fully protected document. This statement applies to the measured labels only. One hybrid confirmation page also exceeded the 5% extra masking ceiling.

The original freeze failed. A diagnostic that **supplied the annotated values** to the compact profile protected all 11,180 labels in 1,963 previews on the original set, leaving 37 holds. That is label-assisted evidence for explicit declarations. It cannot be used as an automatic detection score. During confirmation, an added prediction suppressed a GLiNER check elsewhere in a document. The repair considers both sets of triggers and runs GLiNER at most once. It recovered one street label and one full document on confirmation, while masking an extra 391 unlabeled characters on that set.

**Decision criteria.** Every 500-document page needs at least 95% previews, at least 99% complete previews and 99% complete spans, exact restoration of every echo, no incomplete credentials, and at most 5% other characters masked. Credential labels here are `password`, `pin`, `api_key`, `http_cookie`, `cvv` and `creditcardcvv`. None of the six comparisons passed all criteria. The separate V7 check also stops on a changed denominator, including 482 versus 488 processed rows on one 500-row NVIDIA page. Its equal-denominator rule remains in place. The [V8 comparator](../evaluation/compare_previews.py) reports gains, losses and changes in holds against fixed page digests.

## Speed and cost

Measurements below use a running compact gateway, a loopback fixture and two assigned logical CPUs. Separate the cost of starting a client from inference time. These timings do not predict internet, cloud generation or long-file OCR latency.

| Measurement on the final runtime | Count | Median | p95 |
| --- | ---: | ---: | ---: |
| Fresh `ask` process, short contact | 25 | 77.61 ms | 99.68 ms |
| Warm `ask --jsonl` process, same contact | 100 | 10.44 ms | 17.07 ms |
| Gateway overhead vs direct echo, 58 chars | 300 pairs | 9.70 ms | 18.52 ms |
| Gateway overhead vs direct echo, 136 chars | 300 pairs | 12.26 ms | 18.99 ms |
| Gateway overhead vs direct echo, 288 chars | 300 pairs | 14.03 ms | 22.65 ms |
| Gateway overhead with changed answer, 288 chars | 100 pairs | 17.30 ms | 22.74 ms |

The first JSON Lines request took 569 ms. The 7.4× median advantage only applies to subsequent short calls versus starting a fresh CLI each time. The pinned local model took a median 1.52 s on the 36 typed-reference tasks. Changing language runtimes cannot remove generation time.

With 30 eight-turn chats per run, the last turn took 76.2 and 63.7 ms at the median without reuse versus 31.6 and 31.8 ms with [30-second input offset reuse](assistant.md#speed-up-repeated-history). This setting defaults to off. It never reuses a provider answer. The repeat-mask vault benchmark used 80 trials at a fixed test clock. The median for 512 existing values fell from 6.34–6.39 ms on V7.1 to 4.78 ms on the final build. Single-value operations became slightly slower, from 0.13–0.14 to 0.16 ms.

An earlier alternating V7.1 / original V8 / original V8 / V7.1 comparison found no broad speedup for single calls. Fresh `ask` was 78.0–78.2 ms in V7.1 and 73.1–76.5 ms in that V8 build. The 288-character echo overhead rose from about 14 to 15 ms at the median. One V8 run exceeded 30 ms at p95. These are host measurements, not service guarantees.

### Preview time by source

The large coverage runs shared the machine with other jobs. The table records their per-page p95 ranges in milliseconds. The timer covers preparation through serialization of successful previews and excludes restoration, human review and inference.

| Set | Compact AI4Privacy | Compact NVIDIA | Hybrid AI4Privacy | Hybrid NVIDIA |
| --- | ---: | ---: | ---: | ---: |
| Original | 35–67 | 173–183 | 40–171 | 277–1,091 |
| Confirmation | 21–69 | 128–155 | 29–110 | 141–423 |
| New audit | 73–202 | 316–329 | 49–140 | 199–297 |
| Serial repeat on audit subset | 16–37 | 73–155 | 19–68 | 177–300 |

For the last row, select every fifth document starting at index 0 on each of the four new pages. Run compact, hybrid, hybrid and compact in sequence on two logical CPUs. Each run produced 387 previews among 400 inputs. Timings vary with contention and document length. Hybrid loads both models even when only compact runs.

The bundled detector data now takes 1,434,268 extracted bytes across three files, down from 2,200,129 across two. The V8 window classifier accounts for 595,464 bytes. The compressed source archive grew. Expanded weights can raise memory use. This measure excludes the staged ONNX models, the local language model and Python wheels. The [rebuild instructions](local-ner.md) reproduced the checked-in classifier byte for byte.

## Other release checks

| Check | Outcome |
| --- | --- |
| Clean Python regression, three CI shards | V7.1 passed 1,755 tests. V8 passed 2,022. Zero skips and failures on each run. The V8 focused run passed 519. |
| Node 24.22.3 workbench | 38 tests, type check and production build passed. File #8,412 reproduced ₹94.2 crore allowed and ₹17.8 crore excess. |
| Review and routing fixtures | Dispatch matched inspected bytes. Duplicate dispatch returned HTTP 409. No unapproved calls in the review test. Seven routing scenarios checked. |
| Signed archive drill | A disposable Ed25519 lab key signed the qualification archive. Verification covered 567 artifacts. Offline install and model startup succeeded. Direct answer quality failed as noted above. |
| Portable offline evaluation kit | Tested installation in a Linux network namespace with loopback only, 82 locked wheels, local model, both detectors, test Codex registration, renewal, human CLI, masked agent pipe and MCP, public receipt key and local draft. |

The separate portable ZIP has file checksums and a software inventory. It has no production signature. The lab signing drill does not authenticate that ZIP. Live OpenRouter inference, independent site acceptance, the previous sealed test and physical air-gap validation are outstanding. The owner controls release, merge and deployment.

## Reproduce the evaluation

### Check the published counts without downloading examples

From the source-and-evidence ZIP, open the `kavach` directory. Use Python 3.12 with the [prepared dependencies](v7-checks.md). The first command below reports the audit and **exits 1** because the candidate missed the targets. The second checks the integrity of all six comparisons against the packaged evidence. Its success only means the reports are internally consistent.

```sh
python -m evaluation.compare_previews --audit ../evidence/pairs/audit/base-hybrid.json ../evidence/pairs/audit/rc-hybrid.json
python ../evidence/tools/check_reports.py
```

### Rebuild fixed pages

On a connected staging host, choose a private work directory. Stage the [pinned NVIDIA test split and training environment](privacy-core-v5.2.md#reproduction) in `$work`. Only `test.parquet` is needed for this replay. Respect the terms for both datasets. The AI4Privacy service can change. The [page hashes](../evaluation/v8_pages.json) must match exactly.

```sh
umask 077
for i in $(seq 6000 100 10900); do
  curl -fsSL --retry 3 "https://datasets-server.huggingface.co/rows?dataset=ai4privacy%2Fpii-masking-200k&config=default&split=train&offset=$i&length=100" -o "$work/ai$i.json" || exit 2
done
export KAVACH_LAB_PYTHON="$work/venv/bin/python"
bash evaluation/disconnected.sh -m evaluation.v8_pages "$work" "$work/original"
bash evaluation/disconnected.sh -m evaluation.v8_pages --confirmation "$work" "$work/confirmation"
bash evaluation/disconnected.sh -m evaluation.v8_pages --audit "$work" "$work/audit"
```

Use fresh destination directories. The first two original groups, `dev` and `validation`, are excluded from the final comparison. The datasets contain synthetic personal data. Keep the raw records and temporary outputs private.

### Score one revision

Set `COMPACT` and `GLINER` to the absolute paths of the [staged detectors](local-ner.md). Use the gateway environment for inference. The example below uses Bash. Exit status 1 with a complete report indicates unmet targets. Check for errors before comparing.

```sh
export KAVACH_LAB_PYTHON="$PWD/.venv/bin/python"
bash evaluation/disconnected.sh -m evaluation.review_coverage --paired \
  --assets "$COMPACT" --gliner "$GLINER" "$work/audit"/audit{1,2}-{ai,nv}.json > "$work/rc-hybrid.json"
```

Omit `--gliner "$GLINER"` for compact. For the first two rounds use `"$work/original"/test{1,2}-{ai,nv}.json` and `"$work/confirmation"/reserve{1,2,3,4}-{ai,nv}.json`. To obtain baseline reports, export the V7.1 commit into a separate directory and copy only the V8 `evaluation/review_coverage.py` harness into its `evaluation` directory. Run the same commands in that directory using the same absolute environment and asset paths and a new output name. Run `evaluation.compare_previews` in the V8 source tree with `--v8-final`, `--confirmation` or `--audit` and the corresponding baseline and candidate reports, in that order.

### Exercise task quality and speed

Set `MODEL` to the directory of [pinned local assets](../evaluation/qualification/model-assets.json). In the source-and-evidence ZIP, run the last two commands from `kavach`. Check all individual exit statuses. Run timing commands separately from the [full regression](v7-checks.md).

```sh
bash evaluation/disconnected.sh -m evaluation.draft_replay --model "$MODEL" --compact "$COMPACT" --gliner "$GLINER"
bash evaluation/disconnected.sh -m evaluation.local_answers --model "$MODEL" --compact "$COMPACT"
bash evaluation/disconnected.sh -m evaluation.field_workflows --configured
bash evaluation/disconnected.sh -m evaluation.field_workflows --configured --assets "$COMPACT" --gliner "$GLINER"
bash evaluation/disconnected.sh -m evaluation.changed_reply --assets "$COMPACT"
bash evaluation/disconnected.sh -m evaluation.compact_latency "$COMPACT" --cli --pairs 25
bash evaluation/disconnected.sh -m evaluation.compact_latency "$COMPACT" --jsonl --pairs 100
bash evaluation/disconnected.sh -m evaluation.compact_latency "$COMPACT" --history normal --pairs 30
bash evaluation/disconnected.sh -m evaluation.compact_latency "$COMPACT" --history reuse --pairs 30
bash evaluation/disconnected.sh "$PWD/../evidence/tools/verified_tasks.py" --model "$MODEL"
bash evaluation/disconnected.sh "$PWD/../evidence/tools/verified_cli.py"
```
