# Kavach V5.3 · Unfamiliar documents and live OpenRouter

12 December 2026 · Candidate runtime `ff19c63e4e76a7af4fe4c5bcde38ad80216df62d` · Baseline `035aba82b0b0c3059dd0004b1f8f32b6920880f1`

**Decision. Keep free-form cloud requests under review.** The compact profile protected more identifiers on new NVIDIA records. It still missed 561 complete labels and parts of 82 others. On another dataset it made no measurable difference. Never send production secrets to test the service.

## Live cloud checks

We checked the [OpenRouter model list](https://openrouter.ai/api/v1/models) and [zero data retention catalog](https://openrouter.ai/api/v1/endpoints/zdr) before trying two listed free routes. The workspace required an HTTPS proxy. Direct requests timed out, so the test harness supplied the workspace proxy to HTTPX for these calls. Production proxy behavior is unchanged. The production gateway performed masking, policy enforcement, request serialization, reply checks and receipt issuance. The test harness ran the local review roles for synthetic data. No customer files or evaluation corpus went to the cloud.

| Free model | Pinned provider | Observed result |
| --- | --- | --- |
| `meta/muse-ember-1.1:free` | `google-vertex/global` | Two reviewed text and two reviewed document calls returned 200. All four answers matched exactly. Reusing each approval returned 409. |
| `scaledown/toolcall:free` | `scaledown/us` | Plain chat returned 400. A submit-only template with an allowed lookup tool returned the expected masked argument. No tool ran. |

The document contained a fictional contact, VAT ID and recovery code, plus 32 received and 5 damaged boxes. Before approving each request the harness checked that the private values and filename were absent, placeholders were present and both counts survived. The model returned 27 and the contact placeholder. The authorized human received the restored address. The agent received the placeholder. For every successful call the receipt request hash matched the serialized request. The pinned requests disabled provider fallback and storage, denied data collection and required ZDR. Those settings cannot independently verify provider retention.

The tool model includes an index on a completed call. Kavach used to reject this reply. It now accepts only an optional integer zero for a single upstream call, discards the index, checks the tool name and arguments, and replaces the provider's call ID. Other indexes, booleans and unexpected fields still fail validation.

## Paired offline tests

We took the next 1,000 distinct valid English records from the [NVIDIA synthetic test split](https://huggingface.co/datasets/nvidia/Nemotron-PII), excluding the earlier 500 and exact matches from training and validation. We used the first 500 to diagnose failures. We reserved the second 500 for comparison after the code freeze. No weights were retrained. The revisions used the same compact detector and the same pages.

| Reserved 500 records | V5.2 | V5.3 |
| --- | ---: | ---: |
| Held records | 9 | 9 |
| Full labels / 3,990 | 3,181 (79.72%) | 3,347 (83.88%) |
| Partial labels | 116 | 82 |
| Completely missed labels | 693 | 561 |
| Documents with every label covered / 491 | 143 | 190 |
| Exact human echoes / 491 | 432 | 437 |
| Hidden characters outside annotations / 367,236 | 8,672 | 8,766 |

Coverage excludes 66 labels in the held records. A full label requires every annotated character to be masked. An exact echo tests reversible output handling. The offline check measures local preparation before the final outbound guard. A missed label signals risk even when a later review might stop dispatch.

API keys improved from 16 to 28 of 35, HTTP cookies from 0 to 22 of 25, employee IDs from 30 to 38 of 40 and blood types from 0 to 25 of 29. Occupations remained weak at 18 of 182. The extra 94 hidden characters outside annotations represent a possible utility cost. The development page improved from 3,171 to 3,356 full labels out of 4,054 with 18 holds in both revisions.

On [AI4Privacy](https://huggingface.co/datasets/ai4privacy/pii-masking-200k) English rows 1700–1999 both revisions covered 702 of 1,007 labels, fully covered 107 of 300 records, and returned 275 exact echoes. There were no holds.

### Existing public regression cases

The [40 cases](../evaluation/independent_v52.json) informed this development cycle. They no longer provide blind evidence. Complete passes require privacy, retained facts and exact restoration.

| Profile | V5.2 passes | V5.3 passes | V5.3 full spans | V5.3 retained facts |
| --- | ---: | ---: | ---: | ---: |
| Rules | 30/40 | 35/40 | 35/40 | 48/48 |
| Compact | 34/40 | 39/40 | 40/40 | 47/48 |
| GLiNER | 23/40 | 24/40 | 40/40 | 35/48 |

Compact still hid a public dock number. We kept the protection for ambiguous location data. The nine-case industry replay still expects protected amounts to remain public.

## Reproduce the document comparison

Follow the [training environment setup](privacy-core-v5.2.md#reproduction) to obtain the two pinned Parquet files and hashed Python dependencies. From the V5.3 repository root, generate the exact pages in a private temporary directory. The raw records are excluded from the distribution.

```sh
"$work/venv/bin/python" - "$work" <<'PY'
from evaluation.train_identifiers import records
from pathlib import Path
import json, sys
root = Path(sys.argv[1])
seen = set()
for _ in records(root, "train", seen, 22000):
    pass
for i, (text, spans) in enumerate(records(root, "test", seen, 1500)):
    if i % 500 == 0:
        rows = []
    labels = [dict(start=s["start"], end=s["end"], value=s["text"], label=s["label"]) for s in spans]
    rows.append(dict(row_idx=i, truncated_cells=[], row=dict(source_text=text, language="en", privacy_mask=labels)))
    if len(rows) == 500:
        (root / f"page{i//500}.json").write_text(json.dumps(dict(rows=rows)))
PY
bash evaluation/disconnected.sh -m evaluation.english_coverage "$work/page2.json" --assets "$COMPACT"
bash evaluation/disconnected.sh -m evaluation.independent_v52 --assets "$COMPACT"
```

Use the same input and assets on both revisions. The reserved page SHA-256 is `8198b89bbbc7c6e3a7da56516b1317d002ad0978fccf5c3c9701015ba6120330`. The included evidence contains aggregate metrics and sanitized status records. Future tests should reserve new data.
