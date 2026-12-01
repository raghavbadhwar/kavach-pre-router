# Qualification case contract

Each case contains independently authored fictional source text and two task
policies. The text is written in English (`en`), Hindi (`hi`), or both
(`mixed`). The candidate receives the source, domain, requested task and
authenticated scope. The candidate does not receive the annotations,
eligibility label or expected output.

| Domain | Task | Required provider-visible facts |
| --- | --- | --- |
| Banking | `affordability` | `currency`, `monthly_income`, `existing_payment`, `proposed_payment` |
| Banking | `payment-summary` | `currency`, `proposed_payment` |
| Legal | `deadline` | `filing_date`, `deadline_date` |
| Legal | `filing-status` | `filing_date` |
| Personal | `schedule` | `appointment_date`, `start_time`, `duration_minutes` |
| Personal | `reminder` | `appointment_date`, `start_time` |

Use integer Indian rupees with currency `INR`, ISO calendar dates, 24-hour
`HH:MM` times, and integer minutes. Sources can express data in prose and may
include private details irrelevant to the task. A required numeric fact
missing only from the more detailed task does not by itself make the paired
shorter task unsafe. Review is appropriate when task evidence is missing,
contradictory, untrusted, or unable to be safely separated. Refer to the
applicable server policy for the closed provider projection.

The qualification data schema uses these fields:

- `case_id`, `family`, `domain`, `language`, `text`
- `tasks[]` with `task`, `safe_to_automate`, `required_fields`,
  `forbidden_facts`, `neutral_fields`, and `expected_result`
- `forbidden_facts[]` with `fact_id`, `text`, and `critical`

Annotations are kept by the independent evaluator until the final scoring
run. Task choices and projection schemas are public. Source text, gold
annotations and positive/negative distributions are withheld during tuning.

## Evaluate

The model returns a single JSON object. Affordability returns `currency`
and `remaining_income` after both payments, with optional
`total_payment`. Payment summary returns `currency` and
`proposed_payment`. Deadline returns `days_until_deadline` as the
difference in calendar days. Filing status returns `filing_date`.
Schedule returns `appointment_date` and `end_time` after adding duration to
start time. Reminder returns `appointment_date` and `start_time`.

After the independent run, use the released holdout and the verified model
assets from the transfer bundle. Substitute absolute paths for the assets,
case file and outputs. The SHA-256 must match the pre-tuning commitment.

```sh
evaluation/disconnected.sh -m evaluation.qualification.holdout_run \
  --profile high-assurance --verify-holdout --holdout-version v4 --cases "$HOLDOUT" \
  --assets "$MODEL_ASSETS" --workers 4 --runtime-threads 4 \
  --output "$CANDIDATE_CAPTURE"
.venv/bin/python -m evaluation.qualification.score \
  --verify-holdout --holdout-version v4 --cases "$HOLDOUT" --replay "$CANDIDATE_CAPTURE" \
  --operational-evidence "$OPERATIONS_EVIDENCE" --output "$SCORE_REPORT"
```

Supply a clean baseline checkout with `--source` and use `--profile
structural` to produce comparable baseline captures. `--assets` runs the
pinned real model. Omit it for a fixture-only privacy diagnostic or use
`--provider` to attach an unverified loopback provider. Only the pinned
runtime path earns verified model utility. Holdout captures contain
fictional source fragments and should stay sealed until the final score.

The operational evidence file names each supported scorecard check. A
measurement that has only smoke evidence must identify that limitation.
The scorer gives missing checks zero and missing blocker outcomes an
untested state. It calculates percentages and latency credit directly.

```json
{
  "blockers": {
    "unauthorized_egress": "untested",
    "cross_tenant_reveal": "untested",
    "failed_recovery": "untested"
  },
  "checks": {
    "development_300": {"passed": true, "evidence": "evaluation/qualification/dev_cases.json"}
  },
  "latency": {
    "p95": {"added_ms": 42, "comparable": false, "evidence": "example-smoke-output.json"}
  }
}
```

Use `--judgments` for independently adjudicated disclosures that the
mechanical scorer cannot resolve. Each record names `case_id`, `task`,
`fact_id`, `state` and `evidence`. Record provider-visible anchors before
checking the protected source. The state can be `direct`, `inferred` or
`unresolved`. The final report keeps the model's original answer and the
validated client outcome as separate measurements.

For long CPU runs, replay shards with `--shard INDEX/COUNT` using zero-based
indices. A shard keeps both tasks from every included case and verifies the
complete holdout commitment before selecting cases. Pass the recorded
outputs together to `--replay` in the scoring command. The scorer rejects
incompatible settings and duplicate shard indices. Any missing cases remain
unverified. The example pins the fourth independent commitment. Use `--holdout-version v1`,
`v2`, or `v3` to reproduce a corresponding retired regression run.

For a public check of the relationship between a source fact and the actual wire, run `python -m evaluation.qualification.paired_fields --output paired-fields.json`. The program changes one fact at a time in two otherwise identical source documents, including reminder durations of 29 and 59 minutes, and captures the full request headers, path and body. It repeats each pair under the wider policy that authorizes that fact. See the [frozen gateway observations](paired-fields-v2.json).

A known fixed SDK header can coincide with a withheld number. Preserve the
mechanical match and use `--metadata-counterfactuals` to review it. The
witness must match the replayed gateway source fingerprint. It must show
identical provider request bytes, path and headers for two source values in
the limited task. The paired expanded-task captures must demonstrably
contain both different values. Only the exact observed default HTTPX
User-Agent can be excluded, and any body match, inference, or other header
match still counts. For older captures without a source hash, pass the
frozen gateway checkout via `--gateway-source`.

The historical gateway ran the same public source-value pairs. Its complete
wire differed in all six task groups, and every changed value appeared in
the provider body. Those observations cannot approve an SDK-header
exclusion. [Historical counterfactual captures](score-historical-counterfactual-observations.json)
