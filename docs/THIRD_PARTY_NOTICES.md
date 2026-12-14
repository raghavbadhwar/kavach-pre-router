# Third-party dependencies

The complete package versions and artifact hashes are recorded in [`requirements.lock`](../requirements.lock). Install dependencies from their upstream distributions. Preserve the applicable license and notice files when redistributing those distributions or their components.

| Direct dependency | License |
| --- | --- |
| MaskFlow SDK, core, India pack and international pack | MIT. The repository includes the [upstream notice](../licenses/maskflow.txt) from the [reviewed source revision](https://github.com/maskflow/maskflow/blob/f5e7a624546ec7591fa253436a984599f6203108/LICENSE). |
| FastAPI and pytest | MIT |
| HTTPX, pypdf and Uvicorn | BSD-3-Clause |
| httptools | MIT. Its wheel retains notices for the bundled http-parser and llhttp code. |
| uvloop | MIT or Apache-2.0. Its wheel retains both notices. The bundled libuv notice is [included separately](../licenses/libuv.txt). |
| cryptography | Apache-2.0 or BSD-3-Clause |
| python-multipart and the OpenAI Python SDK | Apache-2.0 |

The release uses MaskFlow's patterns-only mode. Any separately selected model weights or data assets need their own recorded source, version and notice. The AgentCloak image is used through the separately pinned reference launcher for the authorized evaluation.

## Linux x86_64 event loop and HTTP parser

The CPython Linux x86_64 profile pins uvloop 0.23.0 and httptools 0.9.0 alongside Uvicorn 0.55.0. The other platform profiles keep their existing dependencies. The qualification wheelhouse includes the following CPython 3.12 Linux x86_64 wheels.

| Wheel | SHA-256 |
| --- | --- |
| `uvloop-0.23.0-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.manylinux_2_28_x86_64.whl` | `090865d8ce7a03986755a3ce711b7dd0d4b44eb14ab74368b717f3fad1180208` |
| `httptools-0.9.0-cp312-cp312-manylinux1_x86_64.manylinux_2_28_x86_64.manylinux_2_5_x86_64.whl` | `3e3201fe4d46e0d15d7ff9fafc94a605da9eb82d2c5b9837f0368acb325481f1` |

The uvloop tag pins libuv at `1cfa32ff59c076ffb6ed735bbc8c18361558661f`. The httptools tag pins http-parser at `2343fd6b5214b2ded2cdcf76de2bf60903bb90cd` and llhttp at `0e815792b167a9bd8ace259b95b7da953776c288`. [uvloop source](https://github.com/MagicStack/uvloop/tree/c5f7debaabe98bba70859aa0120db243775c255c) · [libuv license](https://github.com/libuv/libuv/blob/1cfa32ff59c076ffb6ed735bbc8c18361558661f/LICENSE) · [httptools source](https://github.com/MagicStack/httptools/tree/104198474662752f4f4845c79007100829aff442)

## Compact identifier model

The [decision tree](../kavach_prerouter/_identifier_weights.py) is trained on
[Nemotron-PII by NVIDIA Corporation](https://huggingface.co/datasets/nvidia/Nemotron-PII/tree/b70ffaf5ff39e079776134c5bf4381f00a9fd1ed)
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
Kavach selected synthetic English records, converted labeled spans to token
features, fitted a classifier and reduced it to integer decisions. The original
records are downloaded separately. NVIDIA does not endorse this adaptation.

Offline training uses a [separate lock](../evaluation/identifier-training.lock)
for PyArrow (Apache-2.0), NumPy, SciPy and scikit-learn (BSD-3-Clause) and
their dependencies. Keep the license notices in installed distributions if
redistributing a training environment.

The [compact profile vocabulary](../kavach_prerouter/_profile_terms.py)
uses the same NVIDIA Corporation Nemotron-PII source and [CC BY 4.0
license](https://creativecommons.org/licenses/by/4.0/). Kavach lowercased
recurrent attribute phrases and filtered them by annotation frequency
with [this script](../evaluation/train_profile_terms.py). No source documents
are bundled with the vocabulary.

The [compact context weights](../kavach_prerouter/context.bin) are derived
from [NVIDIA Corporation, Nemotron-PII](https://huggingface.co/datasets/nvidia/Nemotron-PII)
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Kavach
converted synthetic span annotations to binary token labels, trained a
linear classifier on hashed text features and quantized the resulting
coefficients. [Training code](../evaluation/train_context.py).

V6.3 retrains the compact context weights on additional validated NVIDIA
Nemotron-PII records and derived occupation examples. The [phrase verifier
data](../kavach_prerouter/_verified_phrases.py) is also derived from
[NVIDIA Corporation, Nemotron-PII](https://huggingface.co/datasets/nvidia/Nemotron-PII)
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
The [trainer](../evaluation/train_phrases.py) lowercases phrases and
selects them by labeled and total document frequency. The original
dataset and external ONNX assets are excluded from the source archive.

## Occupational vocabulary

The compact detector includes a modified extract of the [O*NET® 30.0 Database](https://www.onetcenter.org/db_releases.html) by the U.S. Department of Labor, Employment and Training Administration (USDOL/ETA), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). O*NET® is a trademark of USDOL/ETA. Kavach converts words from Alternate Titles, Sample of Reported Titles and Task Statements into rounded likelihood scores in `kavach_prerouter/roles.json`. USDOL/ETA has not approved, endorsed or tested these modifications.

## V8 compact window classifier

The [window weights](../kavach_prerouter/window.npz) are derived from [NVIDIA Corporation, Nemotron-PII](https://huggingface.co/datasets/nvidia/Nemotron-PII/tree/b70ffaf5ff39e079776134c5bf4381f00a9fd1ed) and the [O*NET® 30.0 Database](https://www.onetcenter.org/db_releases.html) by USDOL/ETA. Both sources are licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Kavach grouped the English synthetic annotations, combined hashed features with derived title scores and generated examples, trained a token classifier and quantized its weights. Neither source has tested or endorsed the classifier. Keep these attributions with redistributed weights.

The [separate CPU training environment](../evaluation/window-training.lock) includes PyTorch 2.8.0+cpu (BSD-style license and bundled third-party notices) and NumPy 2.2.5 (BSD-3-Clause and bundled third-party notices). Keep distribution license files with any copied wheels or training environment. The gateway does not require PyTorch.
