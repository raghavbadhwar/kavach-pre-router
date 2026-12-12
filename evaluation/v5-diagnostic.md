# Reproducible English masking diagnostic

Run from the checkout root with the pinned Python 3.12 dependencies installed.

```sh
.venv/bin/python -m evaluation.v5_cases
.venv/bin/python -m evaluation.v5_diagnostic > /tmp/kavach-diagnostic.json
```

For additional isolation on Linux, substitute `bash evaluation/disconnected.sh` for the interpreter. That wrapper prints a namespace report on its own line before the JSON.

## Fixture

The frozen JSON Lines stream SHA-256 is `00be4c8a47c8a87cf4a6a30d670ec0d303ce06f72151fdcded3728b9e0bf29b6`. The digest covers each UTF-8 source, industry, format, private span offsets and control offsets in generation order. Source values are synthetic. Handle generated identifiers as fixtures only. Some plausible strings could coincide with real people or identifiers. Never route them to a live provider.

Each of 10 industry contexts appears with five textual forms, 1,000 documents per combination. There are 50,000 unique texts and 70,000 private occurrences across 20 equally weighted categories. Each category appears 3,500 times. The set contains 10,000 neutral-only documents, 10,000 single-occurrence documents, 10,000 documents with a repeated value and 20,000 documents with two different categories. Each document includes three designated public values. Industry variation uses office labels drawn from ten sectors. It does not approximate each sector's full workflows.

This diagnostic uses generated templates, fixed labels and deterministic values. It is public regression evidence. It cannot measure independent holdout performance, operational prevalence or general English accuracy. Repeated templates and values are correlated. Avoid interpreting rows as independent trials. Preserve the fingerprint when comparing versions.

## Scoring

The runner calls the real baseline assistant `mask_prompt` and the real `check_reply` on the masked echo. A fresh in-memory stand-in captures the exact source ranges supplied to the text plan and substitutes reversible tokens. The score is for the default rule path. This exercise excludes optional neural inference, encrypted vault operations, transport, public API authentication, document extraction, cloud policy and generated answers.

- `full / processed_spans` measures complete coverage. All characters of each private occurrence must lie in protected ranges. Any visible fragment fails. `partial` and `missed` distinguish incomplete coverage from an entirely untouched value.
- `held_rows` and `held_spans` identify requests stopped by the masker. These are excluded from conditional coverage. Use `full / required` alongside that figure to expose coverage lost through holds.
- `controls_masked / processed_controls` counts public fields with any masked character. `neutral_changed / neutral_processed` flags any alteration to a processed public-only document.
- `exact_echo / processed_rows` tests byte-equivalent Unicode round trips on the echo, including cases that exposed private values. Exact restoration by itself is insufficient for success.
- `successful_rows / rows` requires complete private coverage, retained public values, unchanged neutral-only documents and exact restoration. Holds and reply rejections fail this measure. It does not establish semantic task quality.
- Missing counters represent zero. Unexpected exceptions terminate the run. The runner checks the source-tree hash at the beginning and end and refuses a run with changed Python sources. Archive the exact Git SHA separately.

## Baseline

To compare against an earlier implementation, copy the same two evaluator modules into a temporary export and use the same dependency environment.

```sh
root="$PWD"
base="$(mktemp -d)"
git archive 74ba8d4 kavach_prerouter | tar -xf - -C "$base"
mkdir "$base/evaluation"
cp evaluation/v5_cases.py evaluation/v5_diagnostic.py "$base/evaluation/"
(cd "$base" && PYTHONPATH= "$root/.venv/bin/python" -m evaluation.v5_diagnostic > previous.json)
```
