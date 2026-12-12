# Kavach V5.1 · English masking and reply fidelity

12 December 2026 · Runtime `607d299300262ff02874cd88329fe37d6c55e1fa` · [V5 baseline](privacy-core-v5.md) `6dfa7db6a395ab3a3d5f0d9f4de8c02828485c5f`

**Use local review for free-form cloud requests.** For fixed workflows, prefer templates with explicit private slots. If timing information is sensitive in your use case, declare it private. The local detectors now preserve isolated counts and durations in instructions such as “reply within 14 days”. Explicit policy spans still take precedence. Personal attributes such as labeled heights, eye colors and postal codes receive additional protection.

## Industry replay

| Profile | V5 passed | V5.1 passed | Exact echoes | Neutral values retained | Task facts retained |
| --- | ---: | ---: | ---: | ---: | ---: |
| Rules | 7/9 | 7/9 | 6/6 | 5/6 | 6/8 |
| Compact | 7/9 | 8/9 | 6/6 | 2/6 | 6/8 |
| GLiNER | 3/9 | 7/9 | 4/6 | 0/6 | 5/8 |

All three profiles held all three expected cases. The unchanged scorer requires full restoration, task facts and privacy checks for a dispatch to pass. Neutral values are recorded separately. GLiNER still hides every neutral control, and a shift duration was lost. All profiles protect amounts the finance case expects to disclose. The rules replay flags the initial “Y.” inside the unrelated visible station code “IVORY.” The patient name itself was masked. The scorer and currency policy are unchanged.

## New comparison after the code freeze

[AI4Privacy synthetic English rows 1500–1599](https://datasets-server.huggingface.co/rows?dataset=ai4privacy%2Fpii-masking-200k&config=default&split=train&offset=1500&length=100) supplied 327 annotated spans in 100 records. Page SHA-256 `ec06f8d5b1a462c80e02e9c9733c604cf2ea968217c8a0965e130148612ba8af`. Each run processed all records. This public training data may have appeared in model training.

| Profile | Fully hidden labels | Fully covered records | Exact echoes | Other characters hidden |
| --- | ---: | ---: | ---: | ---: |
| Compact V5 | 235 | 44 | 93 | 364 |
| Compact V5.1 | 237 | 45 | 93 | 364 |
| GLiNER V5 | 298 | 79 | 66 | 1,117 |
| GLiNER V5.1 | 300 | 80 | 65 | 1,117 |

Each profile fully covered one additional record. GLiNER lost one exact echo. This is too small a sample to establish a general improvement. These numbers measure protection before dispatch and local echo checks. They cannot establish task quality or release safety.

An earlier 300-record development sample (rows 1200–1499) informed imperial height handling. On a separate 100-row development page we also tried extending the model prompt with seven entity labels informed by the [GLiNER model card](https://huggingface.co/vicgalle/gliner-small-pii). Full matches fell from 280 to 279 and hidden characters outside annotations rose from 1,366 to 1,449. We retained the existing model prompt.

## Reproduce

Use Python 3.12 and the [pinned detector assets](local-ner.md). Save the linked dataset page locally, then run the same commands at both commits. Supply a separate assets directory for each model. The industry replay exits with status 1 while any case fails.

```sh
.venv/bin/python -m evaluation.english_coverage page.json --assets "$ASSETS"
KAVACH_ASSIST_NER_DIR="$ASSETS" .venv/bin/python -m evaluation.assist_replay
bash evaluation/disconnected.sh -m evaluation.v5_diagnostic
```

## Generated cases and verification

The [frozen regression](../evaluation/v5-diagnostic.md) improved from 49,360 to 50,000 successful round trips out of 50,000. Both versions covered all 70,000 synthetic sensitive spans. A field label immediately before a token could previously look like a name in the split reply. The new check requires the heading and token together in the approved request. It only affects the pattern detector's isolated name match. Explicit terms and model checks remain active. This regression uses repeated layouts and simulated storage.

261 focused Python checks passed including local models, cloud simulation, policy, CLI integration, isolation and reply handling. The full V5 test count refers to the earlier build. Live cloud inference, independent sealed qualification and deployment remain unverified.
