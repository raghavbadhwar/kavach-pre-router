# Local multilingual role attribution experiment

A single-thread encoder assigned roles to 45 public synthetic notes. Each group reused the same numeric literals across an affirmative statement, a distractor, an alternative, a copied example, and a private annotation. The model used separate English and Hindi label descriptions as anchors. It selected the nearest task-specific average by cosine similarity. The evaluation used no learned threshold and no qualification holdout.

| Role | Correct classifications | Predicted affirmative |
| --- | ---: | ---: |
| Affirmative | 6 of 9 | 6 |
| Distractor | 2 of 9 | 2 |
| Alternative | 8 of 9 | 0 |
| Copied | 8 of 9 | 0 |
| Private | 9 of 9 | 0 |

The model classified 33 of 45 roles correctly. English and mixed language each scored 12 of 15. Hindi scored 9 of 15. Two English notes containing earlier or unrelated events were classified as affirmative. The deterministic comparison at `18bc2a7` accepted five of nine affirmative notes and incorrectly accepted four copied or private notes. Requiring both checks would retain four affirmative notes and reject all 36 negatives in this small set. That combination loses one valid result and warrants no authorization change. The gateway continues to rely on deterministic provenance rules and holds.

The MIT-licensed model was `intfloat/multilingual-e5-small` at revision `614241f622f53c4eeff9890bdc4f31cfecc418b3`. The published CPU int8 ONNX artifact and tokenizer total 135,429,554 bytes, or 129.2 MiB. The replay verified each file's size and SHA-256 against the publisher's pinned LFS metadata before opening it. One thread on the Intel Xeon Platinum 8573C measured 4.682 ms warm median and 6.218 ms warm p95 for tokenization, embedding, and classification. Setup, including hash checks and encoder initialization, took 2.627 seconds. These are one-process synthetic measurements. [Pinned model card](https://huggingface.co/intfloat/multilingual-e5-small/blob/614241f622f53c4eeff9890bdc4f31cfecc418b3/README.md) · [Published artifact digests](https://huggingface.co/api/models/intfloat/multilingual-e5-small/revision/614241f622f53c4eeff9890bdc4f31cfecc418b3?blobs=true)

The separate Python 3.12 environment verified the dependency hashes in the evaluation lock. It ran ONNX Runtime 1.23.2, Tokenizers 0.22.2, and NumPy 2.3.5. The experiment ran in a private Linux network namespace with loopback alone. Both non-loopback probes returned `ENETUNREACH`. The isolated replay consumed staged artifacts and all inference stayed local. [ONNX Runtime MIT license](https://github.com/microsoft/onnxruntime/blob/v1.23.2/LICENSE) · [Tokenizers Apache-2.0 license](https://github.com/huggingface/tokenizers/blob/v0.22.2/LICENSE) · [NumPy BSD license](https://github.com/numpy/numpy/blob/v2.3.5/LICENSE.txt)

With public assets and dependencies staged, replay the comparison. The dependency download is a setup operation. The later inference command uses the disconnected wrapper.

```bash
lab=$(mktemp -d)
uv venv --python 3.12 "$lab/venv"
uv pip install --python "$lab/venv/bin/python" --require-hashes \
  --index-url https://pypi.org/simple -r evaluation/qualification/embedding-role-requirements.lock
mkdir "$lab/assets"
repository=https://huggingface.co/intfloat/multilingual-e5-small/resolve/614241f622f53c4eeff9890bdc4f31cfecc418b3
curl -fSsL --proto '=https' --proto-redir '=https' \
  "$repository/onnx/model_qint8_avx512_vnni.onnx?download=true" -o "$lab/assets/model.onnx"
curl -fSsL --proto '=https' --proto-redir '=https' \
  "$repository/onnx/tokenizer.json?download=true" -o "$lab/assets/tokenizer.json"
KAVACH_LAB_PYTHON="$lab/venv/bin/python" evaluation/disconnected.sh \
  -m evaluation.qualification.embedding_roles --asset-dir "$lab/assets"
```

[Observed role predictions and timing](embedding-role-observed.json) · [Network isolation receipt](embedding-role-isolation.json) · [Evaluation dependency lock](embedding-role-requirements.lock)
