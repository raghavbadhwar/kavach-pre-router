# Pre-freeze CPU model comparison

On 1 December 2026 UTC, the authenticated high-assurance gateway sent six fictional development requests to each pinned CPU model. The six captured provider request bodies matched byte for byte between runs. All requests returned HTTP 200. Each run used a separate loopback llama.cpp server with one inference slot, two runtime threads and greedy decoding. The development inputs are in `model_dev.py` and contain no holdout answers.

| Pinned GGUF | Raw model correct | Checked client correct | Gateway corrections | Peak model RSS | Observed request range |
| --- | ---: | ---: | ---: | ---: | ---: |
| Qwen2.5 0.5B Instruct Q4_K_M | 3/6 | 6/6 | 3 | 617,324 KiB | 5.2–13.2 s |
| Qwen2.5 1.5B Instruct Q4_K_M | 5/6 | 6/6 | 1 | 1,856,668 KiB | 9.4–31.1 s |

The 0.5B model missed affordability, calendar deadline and scheduling. The 1.5B model missed affordability. The gateway's deterministic checks labeled each corrected client answer. The two trials exercised real model inference and recorded the underlying model answers separately. [0.5B captures and results](model-dev-qwen2.5-0.5b-observed.json) · [1.5B captures and results](model-dev-qwen2.5-1.5b-observed.json)

Select the 0.5B model for the release because it matches the historical model for comparison, used less memory, and tied on the six checked client results. Its artifact SHA-256 is `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`. The observed 1.5B model's artifact SHA-256 is `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`. Both used llama.cpp b12900 CPU artifact SHA-256 `a2030e4080284c345ff31209ca4db1221ff31c3e9fa418a326f5740682d73ed2`. [Pinned sources and licenses](model-assets.json)

The separate real-model and gateway processes ran with only loopback networking. Each trace followed 32 processes and threads and found zero non-loopback attempts or unresolved destinations. The other real-model baseline workload was active on the same CPU quota, and `strace` and adjusted scheduling priority added overhead. These request times describe this development run. The holdout and qualification latency run use their own protocols. [0.5B socket trace](model-dev-qwen2.5-0.5b-egress.json) · [1.5B socket trace](model-dev-qwen2.5-1.5b-egress.json)

```sh
export KAVACH_LAB_PYTHON=/path/to/venv/bin/python
for variant in qwen2.5-0.5b qwen2.5-1.5b; do
  output="/path/to/results/model-dev-$variant"
  nice -n 5 evaluation/disconnected.sh -m evaluation.qualification.egress \
    --phase "development-$variant" --output "$output-egress.json" -- \
    -m evaluation.qualification.model_dev --asset-dir /path/to/verified/assets \
    --model-variant "$variant" --threads 2 --output "$output-observed.json"
done
```
