# GLiNER small PII experiment

**Decision.** Offer the English INT8 model as an optional high-recall profile. Keep the final checks and manual review. In an integrated replay of 100 synthetic English texts, only 80 had every annotated character covered. The measured cost also exceeds the 30 ms hybrid target.

## CPU comparison

We tested [AI4Privacy rows 100–199](https://datasets-server.huggingface.co/rows?dataset=ai4privacy%2Fpii-masking-200k&config=default&split=train&offset=100&length=100), a public development sample previously used in [V4](assistant-v4-evaluation.md). The entire downloaded JSON had SHA-256 `0111fbb4d284ee3d748eaf130674423c8328db0e43863f4f5fcf5ca5720114e8`. All 100 rows were processed. Each of the 296 labeled spans required complete character coverage. Masked characters outside labels indicate possible overmasking. Some material outside labels may also deserve protection.

| Detector or pipeline | Full | Partial | Missed | Other characters hidden / 12,950 | Median ms | p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Standard BERT alone | 86 | 18 | 192 | 174 | 31.5 | 57.0 |
| GLiNER alone at 0.50 | 168 | 2 | 126 | 451 | 77.8 | 114.8 |
| GLiNER alone at 0.20 | 245 | 5 | 46 | 987 | 78.3 | 119.8 |
| V5 development rules | 144 | 21 | 131 | 411 | 3.0 | 5.8 |
| Rules and standard BERT | 182 | 20 | 94 | 550 | 34.4 | 60.9 |
| Rules and GLiNER at 0.50 | 224 | 16 | 56 | 838 | 83.6 | 122.5 |
| Rules and GLiNER at 0.20 | 272 | 6 | 18 | 1,363 | 82.8 | 117.8 |

The comparison used a frozen development snapshot derived from `74ba8d4` on 12 December 2026. The SHA-256 of its sorted Python source checksum list was `13e80f90f6d69f72d3c4468febe50a570aa5e161d7353e1520cc232adc4fd568`. Later changes to masking rules can change the combined results. Detection-only rows measure raw character ranges. Combined rows measure local assistant request preparation through the encrypted vault with a distinct release for each input. Three warmups preceded detector timing. Each configuration ran sequentially, with one measurement per row. Times exclude startup, HTTP, reply checks and generation. The host was shared with other development jobs.

A second replay through the integrated loader at 0.20 reproduced 272/296 full spans (91.9%), 6 partial and 18 missed spans, 1,363/12,950 other characters hidden (10.5%) and 131.8 ms p95 request preparation. It protected all 8 labeled phone numbers and 3 SSNs on this sample. Gaps included a CVV, address components, user agents and URLs. This result measures one masking stage. It cannot establish overall privacy, production readiness, task accuracy or actual cloud exposure.

## Implementation and provenance

- [Blinkwrite INT8 ONNX export](https://huggingface.co/blinkwrite-ai/gliner-small-pii-onnx-int8/tree/0f079cbb338b2de74cda307fc10c93409daa1747) of [vicgalle/gliner-small-pii](https://huggingface.co/vicgalle/gliner-small-pii), based on [GLiNER small v2.5](https://huggingface.co/gliner-community/gliner_small-v2.5). The export declares Apache-2.0. The publisher converted the model to ONNX, changed the span mask to an INT64 input and dynamically quantized the weights. No vendor Python code is executed. Model weights are downloaded separately. Retain applicable licenses, attribution, notices and modification records for redistribution.
- Upstream `model.onnx`, 196,778,982 bytes, SHA-256 `2ac41b218b8a87aaf06222fe6431e04b7b2cccb1acc41d1009696ce455014ef7`. Upstream `tokenizer.json`, 8,649,387 bytes, SHA-256 `07d65756a669ff551b99568f8cf6e34a2937462816a15dd77d1c43ee78d2372c`.
- The [local adapter](../kavach_prerouter/gliner_ner.py) uses 26 English labels, the union of overlapping spans and a 0.20 threshold. It preserves whole-word boundaries in windows of up to 512 subtokens including the prompt. An 11-word overlap covers the graph's 12-word span width. Inputs beyond 65,536 characters, 8,192 content subtokens or 32 windows fail closed. A word that prevents safe overlap also causes a hold. These limits do not ensure every entity is detected.
- The isolated benchmark used a separate Python 3.12.14 environment with the repository's hashed core and [optional dependencies](local-ner.md). ONNX Runtime 1.22.1 used the CPU provider with one intra-op and one inter-op thread. A Linux network namespace had no external connectivity. CPU affinity was limited to one logical CPU and virtual memory to 2,800,000 KiB. Peak process RSS was 1,077,204 KiB including both loaded detectors and benchmark dependencies.

## Replay the integrated profile

Use a prepared environment with both locks installed. Stage the files while online and save the dataset page locally. Verify the dataset digest above. Change the CPU index to one available on the host.

```sh
python -m evaluation.stage_local_ner /tmp/gliner-assets --profile gliner
KAVACH_TEST_GLINER_DIR=/tmp/gliner-assets python -m pytest -q tests/test_gliner_ner.py
(
  ulimit -v 2800000
  export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1 TOKENIZERS_PARALLELISM=false
  taskset -c 4 unshare --user --map-root-user --net python -m evaluation.english_coverage \
    /tmp/v4-fresh.json --assets /tmp/gliner-assets
)
```

Use the release checkpoint for the exact tested candidate and any later measurements. This development comparison does not replace independent qualification.
