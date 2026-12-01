# Kavach Pre-Router

A loopback privacy gateway for the [Kavach dossier workbench](https://github.com/raghavbadhwar/kavach). It masks supported identifiers before a configured local provider sees them. It restores placeholders for an authenticated tenant, matter, and session. The workbench owns tender verification and officer approval.

## Install and run the fictional demo

Use Python 3.12. Install the pinned dependencies once, then run the checks and the demo with local fixture providers.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r requirements.lock
.venv/bin/python evaluation/maskflow_smoke.py
.venv/bin/python -m pytest -q
.venv/bin/python -m evaluation.demo
```

To replay File #8,412 in a built checkout of the linked workbench feature branch, run the following from this repository. The demo starts both services on temporary loopback ports and exits after the checks.

```sh
(cd ../kavach && npm ci && npm test && npm run typecheck && NEXT_TELEMETRY_DISABLED=1 npm run build)
.venv/bin/python -m evaluation.demo --workbench ../kavach
```

The demo uses invented identifiers and records exactly what the synthetic provider received. The workbench replay checks the ₹94.2 crore cap, ₹17.8 crore excess, cited evidence, and two-role approval. The demo and tests use no live provider account. [Gateway capture](evaluation/first-roundtrip.json) · [Verification record](evaluation/verification.md)

## Run the gateway against your local provider

Create two distinct key files once and keep them with the SQLite database. The signing key is for a trusted operator or workbench server. The storage key stays with the gateway. To create the files for a new installation:

```sh
mkdir -m 700 kavach-data
(umask 077; openssl rand -hex 32 > kavach-data/signing.key)
(umask 077; openssl rand -hex 32 > kavach-data/storage.key)
export KAVACH_GATEWAY_SIGNING_KEY_FILE="$PWD/kavach-data/signing.key"
export KAVACH_STORAGE_KEY_FILE="$PWD/kavach-data/storage.key"
export KAVACH_DB="$PWD/kavach-data/vault.db"
export KAVACH_LOCAL_URL=http://127.0.0.1:3917
export KAVACH_MODELS=kavach-echo
.venv/bin/python -m kavach_prerouter --port 3916
```

Set the provider origin and model allowlist to match the local service. The origin must use a loopback IP address. Confirm readiness at `http://127.0.0.1:3916/readyz`. A trusted operator can issue a bearer token with `python -m kavach_prerouter --issue-token TENANT MATTER SESSION`. Configure an SDK with the token and base URL `http://127.0.0.1:3916/v1`. The default credential and vault TTL is 1,800 seconds. Use `KAVACH_TTL_SECONDS` to adjust the vault TTL.

## API compatibility

| Endpoint | Supported inputs and behavior |
| --- | --- |
| `GET /readyz` | Gateway startup and local state initialization |
| `POST /v1/chat/completions` | Text messages, function tools and results, JSON-schema response formats, owned file parts, streaming and non-streaming |
| `POST /v1/responses` | Stateless text and message input, function calls and outputs, owned input files, streaming and non-streaming |
| `POST /v1/embeddings` | One string or a batch of strings and validated provider vectors |
| `GET /v1/models` | Provider list filtered to allowed model IDs |
| `POST /v1/files` | Multipart UTF-8 text, Markdown, CSV, and text-based PDF up to 2 MiB. The provider gets masked text under `document.txt` |
| `GET /v1/files/{id}` and `/content` | Scoped metadata and exact original bytes from encrypted local storage, including during provider outage |
| `POST /internal/v1/advice` | Workbench-authorized, closed verifier projection for a configured optional adviser |

Unknown fields, remote media or URLs, provider-native conversation state, unsupported tools, and scanned or encrypted PDFs produce explicit errors. Text and structured JSON fields are examined before dispatch. Send identifiers as strings. JSON number literals that match a recognizer are rejected so the tool's numeric schema stays intact. Provider selection and authorization are server-side settings. The public model routes always use the configured local provider.

The gateway uses one policy-checked HTTP sender with no redirects, environment proxies, or automatic fallback. Optional adviser modes use local structured Ollama output or the typed Decisions API from a configured loopback runtime. Set `KAVACH_OLLAMA_URL` or `KAVACH_DECIDER_URL` only for an installed local runtime. The simulated external test listener receives explicitly authorized synthetic projections only. The workbench verifier and approval sequence run with advisers off.

## Release evidence

- [Independent release goal](CLOUD_CODEX_GOAL.md)
- [Reuse decisions](REUSE.md)
- [Dependency notices](docs/THIRD_PARTY_NOTICES.md)
- [Review checkpoints](docs/superpowers/checkpoints.md)
- [Authorized AgentCloak reference](reference/agentcloak-1.0.0/README.md)
