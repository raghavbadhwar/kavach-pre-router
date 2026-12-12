# Offline PII-Tracer diagnostic

[PII-Tracer](https://huggingface.co/perplexity-ai/PII-Tracer/tree/d25c16f2e57e321f6d2527715c01df9112f956f5) is a roughly 600M-parameter bidirectional Qwen3 encoder with nine PII categories and a separate sensitivity head. The model card declares MIT. See [Zhang et al., PII-TRACE](https://arxiv.org/abs/2609.22200). The evaluation uses the pinned safetensors, config and tokenizer data only. No vendor Python code, remote model loader or runtime integration is involved.

## Results

On 12 December 2026, the standalone detector completed all 100 synthetic English rows from the [second V4 sample](assistant-v4-evaluation.md) on a single Linux x86-64 logical CPU with AVX-512 BF16. The isolated process had its own network namespace. We counted an annotation as fully covered only when the union of predicted spans included every annotated character. All 52 label types were included even when the model's nine categories differ.

| Full coverage | Partial | Missed | Unlabeled characters covered | p95 per row |
| ---: | ---: | ---: | ---: | ---: |
| 227/296 (76.7%) | 6 | 63 | 93/12,950 (0.72%) | 1,365.56 ms |

This covered all 8 phones, 3 SSNs, 11 emails and 8 card numbers, but only 2 of 3 card security codes, 25 of 26 first names, 9 of 11 middle names and none of the 4 amounts. The label set includes job areas and currency symbols. Unlabeled overlap is a proxy for overmasking. Neither measure estimates leak probability on production traffic.

The latency is the 95th ordered wall-clock time from 100 single-row calls after model loading and one smoke example. It includes tokenization, CPU inference and span decoding. Other work ran concurrently on the host. No gateway, policy, network or vault processing was timed. A 1.37-second p95 makes this CPU setup a candidate for an optional offline reviewer. Keep a separate fail-closed policy and measure target hardware before considering synchronous inference. No vLLM, accelerated GPU or quantized result was inferred.

## Reproduction

Use a separate Python 3.12 environment. Obtain the PyTorch wheel from its CPU index. Stage the three files named in the script from the linked revision and the [second 100-row page](https://datasets-server.huggingface.co/rows?dataset=ai4privacy%2Fpii-masking-200k&config=default&split=train&offset=100&length=100) of synthetic English training examples from AI4Privacy. The evaluator rejects any SHA-256 mismatch. Run from the repository root on a host with user and network namespaces and a BF16-capable CPU. Pick a permitted logical core.

```sh
uv venv --python 3.12 /tmp/tracer
uv pip install --python /tmp/tracer/bin/python --only-binary :all: \
  --index https://download.pytorch.org/whl/cpu torch==2.8.0+cpu numpy==2.2.5
uv pip install --python /tmp/tracer/bin/python --only-binary :all: \
  transformers==5.2.0 tokenizers==0.22.2 safetensors==0.7.0
taskset -c 0 env -i HOME=/tmp/tracer PATH=/usr/bin:/bin OPENBLAS_NUM_THREADS=1 \
  OMP_NUM_THREADS=1 TOKENIZERS_PARALLELISM=false HF_HUB_OFFLINE=1 \
  unshare -Urn /tmp/tracer/bin/python evaluation/perplexity_v5.py /path/to/assets /path/to/page.json
```

The script uses stock Transformers with explicit noncausal attention, BF16 backbone weights, the FP32 token classification head and constrained BIOES decoding. It checks the three published example spans before scoring. It skips the separate sensitivity head. This is an independent implementation without full vendor parity certification.

## Older vLLM packaging

The [pplx-pii-masking-vllm snapshot](https://huggingface.co/perplexity-ai/pplx-pii-masking-vllm/tree/15af4e5914603b46c59fa29639f2232e2c4c1992) describes a different source repository and marks its license as “other”. Its serving notes use NVIDIA DGX Spark with vLLM 0.26.0. The test host exposed no NVIDIA device, so that serving configuration was not benchmarked. The 38th score column carries sensitivity and requires raw logits. The published adapter ignores Authorization. Avoid placing it on a shared network. Resolve redistribution rights and verify output parity before considering deployment. The current PII-Tracer model card links to a separately named PII-Tracer-vLLM package.
