# Assistant V4 evaluation

Runtime `ef569ce694cd18a11fc08ac4bf9cab6971bb0454` compared with V3.1 `a293298a64c3942d9d60868cea04b80cd1c1e68d`. The two builds used the same Python environment. All text used for testing was synthetic. This is development evidence. Keep automatic cloud use restricted to approved templates and inspect free-form proposals locally.

## English detection

We used the first two consecutive groups of 100 English rows from [AI4Privacy PII Masking 200k](https://huggingface.co/datasets/ai4privacy/pii-masking-200k), default configuration, training split. The first group informed the rules and wordpiece handling. We retrieved the second group after committing the runtime. The two groups have no identical source texts. They come from the same public training set and are unsuitable for independent certification.

The capture adapter records actual source ranges applied by the assistant’s local request preparation. It calls the regular vault implementation. Each row has its own release and no cross-row memory. A label counts only if every character from its start to its exclusive end is covered. Partial matches count as failures. Two rows with eight labels were held in the first group in all runs. We exclude held rows from the coverage denominator and report them separately. This stage measures detector coverage before any template, reviewer or final cloud check. No sample was sent to a cloud model.

| Sample | V3.1 | V4 default | V4 with English NER |
| --- | ---: | ---: | ---: |
| Rows 0–99, 98 processed | 121/308 (39.3%) | 163/308 (52.9%) | 199/308 (64.6%) |
| Rows 100–199, 100 processed | 116/296 (39.2%) | 138/296 (46.6%) | 177/296 (59.8%) |
| Unlabeled characters masked in rows 100–199 | 411/12,950 | 411/12,950 | 550/12,950 |

The final hybrid run on rows 100–199 covered all 26 first names, 8 last names, 11 email addresses and 8 card numbers. It covered only 3 of 8 phone numbers and 2 of 3 SSNs. Across categories it partially covered 20 spans and missed 99 entirely. Labels include job areas, currencies and other fields an organization may consider public. Unlabeled characters can also be sensitive. The last row measures an overmasking proxy and cannot establish task utility. Neither 99.9% recall nor 98% task utility is established.

The evidence bundle contains scoring scripts, response hashes and aggregate results by label. It omits the source rows. To obtain the same samples while connected, download the [first page](https://datasets-server.huggingface.co/first-rows?dataset=ai4privacy%2Fpii-masking-200k&config=default&split=train) and [second page](https://datasets-server.huggingface.co/rows?dataset=ai4privacy%2Fpii-masking-200k&config=default&split=train&offset=100&length=100). Check the response SHA-256 against the aggregate reports. A dataset refresh can change these bytes.

## Public industry replay

Both V4 configurations passed 7/9. The six expected dispatches restored exactly and the three expected holds made zero provider attempts. The scorer reported zero complete value misses and one fragment match. The patient name was hidden, but its initial `Y.` also occurs in the retained public station label `IVORY.`. The grader searches every surface by substring. The finance fixture expects two amounts and a batch code to stay visible. The assistant masked all three. The original scorer and fixtures remain unchanged. The assistant deliberately protects currency amounts in free text.

## What a release still needs

1. Verify phone and government-ID formats on a separately collected, frozen English evaluation set. Include neutral numeric controls and natural text with mixed formatting. Block release on any critical disclosure.
2. Measure usefulness on complete tasks with operator-defined public fields. Check facts, assignments, numeric accuracy and unnecessary holds alongside masking.
3. Verify the chosen provider, retention agreement and local decision model in their actual deployment. The loopback simulator exercises the protocol only.
4. Complete signed offline installation, recovery and independent site acceptance on the owner's target hardware. The owner controls production merge and deployment.

## Short request latency

For a fictional contact, we measured 100 warm paired gateway and direct HTTP calls after ten warm-up pairs. The provider echoed the request on loopback. Added p95 latency was 5.35 ms with V4 defaults and 61.46 ms with the optional CPU detector. Only the default path met the 10 ms goal. These numbers exclude cloud latency, model generation, cold starts and concurrent load.
