# Third-party dependencies

The complete package versions and artifact hashes are recorded in [`requirements.lock`](../requirements.lock). Install dependencies from their upstream distributions. Preserve the applicable license and notice files when redistributing those distributions or their components.

| Direct dependency | License |
| --- | --- |
| MaskFlow SDK, core, India pack and international pack | MIT. The repository includes the [upstream notice](../licenses/maskflow.txt) from the [reviewed source revision](https://github.com/maskflow/maskflow/blob/f5e7a624546ec7591fa253436a984599f6203108/LICENSE). |
| FastAPI and pytest | MIT |
| HTTPX, pypdf and Uvicorn | BSD-3-Clause |
| cryptography | Apache-2.0 or BSD-3-Clause |
| python-multipart and the OpenAI Python SDK | Apache-2.0 |

The release uses MaskFlow's patterns-only mode. Any separately selected model weights or data assets need their own recorded source, version and notice. The AgentCloak image is used through the separately pinned reference launcher for the authorized evaluation.
