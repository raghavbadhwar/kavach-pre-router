# Offline source-span proposal experiment

The development replay compared deterministic projection with two-pass source-span proposals on seven public synthetic cases. It used the same banking, legal, and personal inputs for both paths. The development policy came from the frozen v1 code at `6b69ea2`. The experiment ran outside gateway authorization.

| Observation | Result |
| --- | --- |
| Deterministic projection | One exact result, four narrative holds, and both unsafe records held |
| Qwen2.5 0.5B Q4_K_M | Zero grounded two-pass proposals across five model probes, including an explicit control |
| Qwen2.5 0.5B proposal latency | 5,066.2 ms median and 5,990.3 ms maximum |
| Qwen2.5 1.5B Q4_K_M | A direct probe of the same explicit control returned an abstention in 12.994 s |
| Unsafe records | Both stopped before any model invocation |

The first pass returned an explicit abstention on the known control with both model sizes. The v1 policy had no independent hint corroborator. No hard case earned an automatic dispatch. The small development sample supports keeping the experiment out of the gateway. It provides no estimate of production accuracy or timing.

The evaluator verifies the staged model and runtime digests before launching the CPU-only binary. The child receives the source and closed output schema in private anonymous descriptors inside an unprivileged Linux network namespace. Output is capped and discarded on error. Each accepted proposal would need two different prompt orders to agree on the exact source span. A separate deterministic checker must still validate the complete original record for conflicts and field meaning. The replay retains only case labels, outcomes, and timings.

With the pinned assets staged locally, replay the public comparison as follows.

```bash
python -m evaluation.qualification.semantic_dev \
  --asset-dir /path/to/pinned/assets \
  --variant qwen2.5-0.5b --probe-control
```

[Public replay results](semantic-dev-qwen2.5-0.5b.json) · [Pinned assets](model-assets.json)
