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
