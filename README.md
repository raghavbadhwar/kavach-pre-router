# Kavach Pre-Router

Kavach is a local privacy gateway for banking, legal and personal records. The default high-assurance profile sends a task-specific subset of facts to a loopback provider. Requests with missing or ambiguous evidence enter local review. The structural compatibility profile masks recognized identifiers and restores them within an authenticated tenant, matter and session.

The qualification lab includes a real CPU model, separate fictional development and evaluation data, an operator recovery drill and an independent release scorecard. [Frozen release and first-request commands](evaluation/qualification/RELEASE_V4.md) · [Qualification criteria](evaluation/qualification/scorecard.md) · [Signed offline installation](evaluation/qualification/offline-operator.md)

## Repository layout

The Python gateway lives at the repository root. The ClearVault dossier review app lives under [workbench/](workbench/README.md). The audited GLiNER2 training kit and notebook are in [training/colab-v2/](training/colab-v2/).

## Install and run the fictional demo

Use Python 3.12. Install the pinned dependencies once, then run the checks and the demo with local fixture providers.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r requirements.lock
.venv/bin/python evaluation/maskflow_smoke.py
.venv/bin/python -m pytest -q
.venv/bin/python -m evaluation.demo
```

To replay File #8,412 with the bundled ClearVault workbench, run the following from the repository root using Node.js 24. The demo starts both services on temporary loopback ports and exits after the checks.

```sh
(cd workbench && npm ci && npm test && npm run typecheck && NEXT_TELEMETRY_DISABLED=1 npm run build)
.venv/bin/python -m evaluation.demo --workbench workbench
```

The demo uses invented identifiers and records exactly what the synthetic provider received. The workbench replay checks the ₹94.2 crore cap, ₹17.8 crore excess, cited evidence, and two-role approval. The demo and tests use no live provider account. [Gateway capture](evaluation/first-roundtrip.json) · [Verification record](evaluation/verification.md)

## Run the gateway against your local provider

From a prepared Python 3.12 environment, initialize a new installation once. The operator commands create private files exclusively. Back up the encrypted state and retain the authoritative revocation ledger separately.

```sh
export KAVACH_GATEWAY_SIGNING_KEY_FILE="$PWD/kavach-data/signing.key"
export KAVACH_STORAGE_KEY_FILE="$PWD/kavach-data/storage.key"
export KAVACH_REVOCATION_DB="$PWD/kavach-authority/ledger.db"
export KAVACH_DB="$PWD/kavach-data/vault.db"
export KAVACH_LOCAL_URL=http://127.0.0.1:3917
export KAVACH_MODELS=kavach-echo
.venv/bin/python -m kavach_prerouter.operator keygen --output "$KAVACH_GATEWAY_SIGNING_KEY_FILE"
.venv/bin/python -m kavach_prerouter.operator keygen --output "$KAVACH_STORAGE_KEY_FILE"
.venv/bin/python -m kavach_prerouter.operator init-ledger --revocations "$KAVACH_REVOCATION_DB"
.venv/bin/python -m kavach_prerouter.operator issue \
  --signing-key "$KAVACH_GATEWAY_SIGNING_KEY_FILE" --revocations "$KAVACH_REVOCATION_DB" \
  --tenant local-bank --matter credit-case --session first-review --domain banking \
  --task payment-summary --actor analyst --capability submit --output kavach-data/analyst.token
.venv/bin/python -m kavach_prerouter --port 3916
```

Set the origin and model allowlist to match your installed local provider. A client uses the issued token and the SDK base URL `http://127.0.0.1:3916/v1`. The default vault TTL and client credential lifetime are 1,800 seconds. `KAVACH_TTL_SECONDS` sets the vault TTL, and the operator's `--ttl` sets the credential lifetime. The provider read timeout defaults to 15 seconds. Operators can set `KAVACH_PROVIDER_READ_TIMEOUT_SECONDS` between 1 and 300 for a slower offline model.

The gateway starts one process by default. On Linux, `--workers 2` or `--workers 4` uses a Uvicorn supervisor and one shared admission limit (`KAVACH_MAX_IN_FLIGHT`, default 16) per launch. Run the supervisor with local storage for the temporary slot directory and the configured state databases. A killed worker releases its slots automatically. During saturation, incoming requests receive HTTP 429 with `Retry-After` and `GET /readyz` continues to check readiness.

High assurance supports six closed tasks across the three domains. The server chooses the projection from the signed credential. An optional `KAVACH_POLICY_FILE` restricts the enabled tasks, for example `{"schema_version":1,"enabled":{"legal":["deadline"]}}`. Restart to activate the edited policy. A completed single-text task includes the verification state described below. A hold returns HTTP 202 and an opaque review ID. Keep the reviewer's credential separate from the submitter's credential. Inspected and approved bytes are bound to the destination, process policy version, matter and task. After an ambiguous delivery failure, inspect the audit trail and create a new review before another attempted send. [Task contract](evaluation/qualification/holdout_contract.md) · [Credential and recovery commands](evaluation/qualification/RECOVERY.md)

```sh
.venv/bin/python -m kavach_prerouter.reviewer --token-file reviewer.token "$review_id" inspect
.venv/bin/python -m kavach_prerouter.reviewer --token-file reviewer.token "$review_id" edit --version 1 --text-file corrected.txt
.venv/bin/python -m kavach_prerouter.reviewer --token-file reviewer.token "$review_id" approve --version "$version" --sha256 "$digest"
.venv/bin/python -m kavach_prerouter.reviewer --token-file submitter.token "$review_id" dispatch --version "$version" --sha256 "$digest"
```

Use the version and SHA returned by each operation. The client prints original source only for an authorized reviewer who requests `inspect --show-source`. Deterministic checks verify single-text arithmetic, dates and times after model inference. The response's `kavach_verification` records whether the model agreed or local calculation corrected it. Verified text streams wait for the complete provider response. File-based model answers carry an unverified status.

`/livez` reports process liveness. `/readyz` checks the vault and active policy locally. An operator with `operate` permission can call `/internal/v1/diagnostics` to probe the configured model list. Fixed-vocabulary audit events go to the process log; raw requests and credentials stay out of those events.

For the existing workbench integration, explicitly set `KAVACH_PROFILE=structural` and issue the legacy credential with `python -m kavach_prerouter --issue-token TENANT MATTER SESSION`. Use a separate state directory and signing key for distinct trust profiles. The compatibility profile supports the protocol surfaces below. High assurance minimizes the task across those surfaces and enforces the review contract.

## Summarize a private document

Run a deterministic local summary with your existing high-assurance submit credential. This works with the gateway running and all model providers offline.

```sh
.venv/bin/python -m kavach_prerouter --submit-document record.txt --token-file kavach-data/analyst.token
```

On a connected Linux host, you can send the task's approved facts to OpenAI through the installed Codex CLI. Use `--review-with-codex` and have a named reviewer inspect and approve the exact Codex input, then dispatch with your submit credential. The original file, filename, extracted text and vault mappings stay local. [Set up and review a Codex release](docs/offline-privacy-operations.md#review-a-document-with-codex)

## Industry identifier handling

Structural mode applies the pinned MaskFlow common and Indian recognizers alongside versioned healthcare and employee identifier rules. Use explicit labels or matching structured keys for lab record codes, health plan member IDs, employee IDs, and payroll IDs. The gateway withholds malformed labeled identifiers before dispatch. Explicit operational month fields preserve the calendar value without releasing a matching protected identifier. Unlabelled free-form health facts and payroll details fall outside this pack's field coverage.

The operator can set `--application` when issuing a credential. A mapping, file, or review issued within a named application belongs to that authenticated application even when the tenant, matter, and conversation labels match another caller's. Legacy credentials continue to own their existing scope.

## API compatibility

| Endpoint | Supported inputs and behavior |
| --- | --- |
| `GET /readyz` | Gateway startup and local state initialization |
| `POST /v1/chat/completions` | Text messages, function tools and results, JSON-schema response formats, owned file parts, streaming and non-streaming |
| `POST /v1/responses` | Stateless text and message input, function calls and outputs, owned input files, streaming and non-streaming |
| `POST /v1/embeddings` | One string or a batch of strings and validated provider vectors |
| `GET /v1/models` | High assurance lists the configured model IDs locally. Structural mode filters the provider’s model list to those IDs. |
| `POST /v1/files` | Multipart UTF-8 text, Markdown, CSV, text-based PDF, and text-only DOCX up to 2 MiB. Opt-in local OCR supports image-only PDF pages in high assurance. The provider gets task-specific facts or masked text under `document.txt`. |
| `GET /v1/files/{id}` and `/content` | Scoped metadata and exact original bytes from encrypted local storage, including during provider outage |
| `DELETE /v1/files/{id}` | High-assurance deletion with a separate scope-matched `delete` credential and a durable reconciliation receipt |
| `POST /internal/v1/advice` | Workbench-authorized, closed verifier projection for a configured optional adviser |

Automatic high-assurance Chat and Responses requests take one task source. Use one user message with a single text item or an owned file reference, or submit a string directly to Responses. System, developer, assistant and tool history stays local. Multiple user messages or multiple parts in the user message require local review to select the operative record.

In high assurance, a CSV upload can carry one record with canonical domain field headers, integer rupees or minutes, an ISO date, or a 24-hour clock time. The header `currency,proposed_payment` followed by `INR,7429` supports a payment summary. Additional records or unknown columns require local review. A multipage text PDF is assessed across its extracted pages. Authorized original-file retrieval preserves the uploaded bytes.

Unknown fields, remote media or URLs, provider-native conversation state, unsupported tools, and encrypted or unprocessable PDFs produce explicit errors. Text and structured JSON fields are examined before dispatch. Send identifiers as strings. JSON number literals that match a recognizer are rejected so the tool's numeric schema stays intact. Provider selection and authorization are server-side settings. The public model routes always use the configured local provider. [File lifecycle, OCR and operator policies](docs/offline-privacy-operations.md)

The gateway uses one policy-checked HTTP sender with no redirects, environment proxies, or automatic fallback. Optional adviser modes use local structured Ollama output or the typed Decisions API from a configured loopback runtime. Set `KAVACH_OLLAMA_URL` or `KAVACH_DECIDER_URL` only for an installed local runtime. The simulated external test listener receives explicitly authorized synthetic projections only. The workbench verifier and approval sequence run with advisers off.

## Release evidence

- [95+ readiness plan, competitive gaps, and paired offline release](docs/readiness-95.md)
- [Independent release goal](CLOUD_CODEX_GOAL.md)
- [Reuse decisions](REUSE.md)
- [Dependency notices](docs/THIRD_PARTY_NOTICES.md)
- [Review checkpoints](docs/superpowers/checkpoints.md)
- [Authorized AgentCloak reference](reference/agentcloak-1.0.0/README.md)

[Decision-model choices for air-gapped banking, legal and personal use](evaluation/qualification/decision-models.md) covers the local model measurements, Perplexity Decider and Ollama adviser contracts, and the boundaries of the AgentCloak comparison.
