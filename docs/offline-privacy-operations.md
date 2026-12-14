# Offline privacy operations

## Run the gateway against your local provider

From a prepared Python 3.12 environment, initialize a new installation once. The operator commands create private files exclusively. Back up the encrypted state and retain the authoritative revocation ledger separately. A local document summary works with the gateway running and the model provider offline.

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

High assurance supports six closed tasks across the three domains. The server chooses the projection from the signed credential. An optional `KAVACH_POLICY_FILE` restricts the enabled tasks, for example `{"schema_version":1,"enabled":{"legal":["deadline"]}}`. Restart to activate the edited policy. A completed single-text task includes the verification state described below. A hold returns HTTP 202 and an opaque review ID. Keep the reviewer's credential separate from the submitter's credential. Inspected and approved bytes are bound to the destination, process policy version, matter and task. After an ambiguous delivery failure, inspect the audit trail and create a new review before another attempted send. [Task contract](../evaluation/qualification/holdout_contract.md) · [Credential and recovery commands](../evaluation/qualification/RECOVERY.md)

```sh
.venv/bin/python -m kavach_prerouter.reviewer --token-file kavach-data/reviewer.token "$review_id" inspect
.venv/bin/python -m kavach_prerouter.reviewer --token-file kavach-data/reviewer.token "$review_id" edit --version 1 --text-file corrected.txt
.venv/bin/python -m kavach_prerouter.reviewer --token-file kavach-data/reviewer.token "$review_id" approve --version "$version" --sha256 "$digest"
.venv/bin/python -m kavach_prerouter.reviewer --token-file kavach-data/analyst.token "$review_id" dispatch --version "$version" --sha256 "$digest"
```

Use the version and SHA returned by each operation. The client prints original source only for an authorized reviewer who requests `inspect --show-source`. Deterministic checks verify single-text arithmetic, dates and times after model inference. The response's `kavach_verification` records whether the model agreed or local calculation corrected it. Verified text streams wait for the complete provider response. Qualified single-file projections can also produce verified results. Older file records without a stored projection keep their earlier verification status.

`/livez` reports process liveness. `/readyz` checks the vault and active policy locally. An operator with `operate` permission can call `/internal/v1/diagnostics` to probe the configured model list. The process log contains fixed-vocabulary audit events. Raw requests and credentials stay out of those events.

For the existing workbench integration, explicitly set `KAVACH_PROFILE=structural` and issue the legacy credential with `python -m kavach_prerouter --issue-token TENANT MATTER SESSION`. Use a separate state directory and signing key for distinct trust profiles. The compatibility profile supports the documented SDK surfaces. High assurance minimizes the task across those surfaces and enforces the review contract. [API compatibility](gateway-api.md)

## Verify amounts and dates

Use the high-assurance gateway above for a supported calculation. This is a separate gateway from the general assistant. The signed credential selects the domain and task. A local document summary uses no model, even with the local provider running. The task-specific Chat Completions endpoint can use a model and checks its answer locally.

With the gateway running, use a second terminal in the same checkout. For this fictional example the operator issues a new `affordability` credential. The earlier `payment-summary` credential selects a different calculation. In a shared deployment keep the signing key with the operator. Give the client only the scoped token file.

```sh
.venv/bin/python -m kavach_prerouter.operator issue \
  --signing-key kavach-data/signing.key --revocations kavach-authority/ledger.db \
  --tenant local-bank --matter credit-case --session amount-check --domain banking \
  --task affordability --actor analyst --capability submit --output kavach-data/amount.token
```

As the authorized client, submit the fictional document. The result should show INR 30 in total payments and INR 70 remaining.

```sh
printf '%s\n' 'currency: INR' 'monthly_income: 100' 'existing_payment: 20' 'proposed_payment: 10' > kavach-data/amount.txt
.venv/bin/python -m kavach_prerouter --submit-document kavach-data/amount.txt \
  --token-file kavach-data/amount.token
```

Two more tested examples use the same command with a separate task credential and file for each row. Put one field on each line.

| Domain and task | Input lines | Expected answer |
| --- | --- | --- |
| `legal` / `deadline` | `filing_date: 2026-12-01`<br>`deadline_date: 2026-12-04` | 3 calendar days |
| `personal` / `schedule` | `appointment_date: 2026-12-06`<br>`start_time: 09:00`<br>`duration_minutes: 30` | 09:30 on 2026-12-06 |

Check the response for a completed answer. A review ID means the task still needs a decision. Local arithmetic cannot establish the accuracy of the source fields, lending suitability or legally applicable deadlines. See the [six task definitions](../evaluation/qualification/holdout_contract.md).

## File deletion and retention

Issue a dedicated `delete` credential for the upload's tenant, matter, session, application, domain and task. Keep it separate from the submit, reveal and named approval credentials. Send `DELETE /v1/files/{id}` using the gateway-visible ID. A persistent intent immediately blocks new content reads and file references. The response tracks the local original, any linked upload review, provider derivative and backup media independently. The local provider must support the bound Files API and maintain stable media identifiers.

HTTP 202 means the derivative still needs reconciliation. Repeat the same DELETE when the configured provider returns. A provider acknowledgement contains the matching ID and `deleted: true`, or HTTP 204. An HTTP 404 requires the provider's explicit `file_not_found` error. Unrecognized responses leave the receipt pending. One gateway worker owns a deletion attempt at a time.

Use `GET /internal/v1/file-lifecycle` for up to 100 scoped receipts, prioritizing pending deletions. An `upload_unconfirmed` receipt indicates the provider may have accepted an upload before acknowledgement or persistence. Reconcile these receipts using the provider's own administrative inventory. The gateway has insufficient evidence to confirm the derivative for such a request. Existing uploaded files without a receipt can be deleted while their original qualified binding remains available. Already expired legacy references require provider reconciliation.

Use a scope-matched `operate` credential with `PUT /internal/v1/file-lifecycle/{id}/hold` and `{"hold":true}` before the retention deadline to preserve original and linked review bytes. Logical access still expires. An authorized operator releases the hold with `{"hold":false}`. Schedule `POST /internal/v1/file-lifecycle/sweep` for each managed scope with a scoped `delete` credential. Each sweep handles up to ten expired or pending records. Shared text mappings retain their own expiry.

The live authority database is separate from content backups. Supported restore tooling scrubs tombstoned originals, compact references and linked reviews from the staged copy before publication, and the gateway continues to enforce the authority. Archived media remain encrypted and the receipt reports `backup_media: unverified`. Media inventory and expiry are site responsibilities. Preserve the current authority across recovery. The previous binary rejects the migrated authority, which prevents a rollback from bypassing deletion. Keep a lifecycle-aware rollback binary. The legacy upgrade drill uses its own isolated pre-upgrade state.

## Operator policy and documents

Set `KAVACH_STRUCTURAL_POLICY_FILE` to a private JSON file and restart the structural service to activate it. For example:

```json
{
  "schema_version": 1,
  "field_aliases": {"case_contact": "employee_name"},
  "allowed_tools": ["lookup"],
  "action": "tokenize"
}
```

Field aliases add a name accepted in structured request JSON. They point to a built-in typed field. The optional permitted tool list gates named function definitions, choices, history and tool responses. An empty list denies all function calls, and MCP and remote tools remain outside the supported protocol. The default `tokenize` action preserves reversible behavior. Selecting `redact` sends `[REDACTED]` without creating reversible text mappings for the request. `aliases` gives recognized person names a stable synthetic name within the scope and redacts other protected values. Synthetic names can collide and should stay out of identity matching. Existing file originals remain available to authorized callers under their separate lifecycle.

Use `python -m kavach_prerouter.field_policy --policy POLICY --synthetic-request REQUEST.json` to apply the structural SDK shape checks and text analysis to a fictional request. Preview reports the rule versions, policy digest, unique protected values, and spans counted once per distinct input text. It infers Chat Completions when `messages` is present and Responses otherwise. Pass `--endpoint /v1/embeddings` for an Embeddings fixture. A rejection uses the gateway's policy error code. Preview uses local stand-ins for scoped aliases and tokens and reports file references as unverified. Service authentication, attachment resolution and provider availability are checked during dispatch.

The structural profile can protect explicit bilingual identities and holds recognized by its rules. When a marked identity is ambiguous or an encoded declared value remains visible, the gateway returns HTTP 422 before contacting the provider. Unlabeled free text may still contain sensitive data after masking. Use the high-assurance profile and its approved task projections when the release policy requires a closed set of output fields.

Explicitly declared bank account numbers, PANs and supported prefixed record identifiers accept groups separated by a single space, nonbreaking space, or hyphen. The gateway binds supported alternate formats of a declared identifier, and the vault stores each original spelling and separator for exact restoration. Marked values with ambiguous or incomplete characters can trigger a hold. A local operator alias overrides built-in alternate labels in structured JSON. Canonical field names are reserved. The structural detector recognizes bounded relationships in English, Hindi and mixed-language payment, care, and personnel text. Known aliases can protect short references when the context identifies the person.

For authenticated model or file submissions that need review, send `X-Kavach-Privacy-Review: required`. The gateway returns HTTP 422 with `privacy_review_required` before preparing the request for a provider. Duplicate or unsupported header values return HTTP 400. The caller keeps the record locally and submits it again after resolving the review decision. Use the qualified profile's existing review workflow for a durable review record. For synthetic structural previews, `--require-review` exercises the same decision.

Qualified single-file references use the encrypted projection bound to the original task, provider and policy version. The deterministic verifier corrects inconsistent model answers and buffers verified streams. Older files without a stored projection retain their earlier verification status. Token-free new files also keep a small separately authenticated projection record, so model use avoids loading the complete original.

Text-only DOCX extraction includes body text, tables, headers, footers, footnotes, endnotes and comments. Embedded media, active content and excessive archives are rejected. For high-assurance scans, provision Poppler and Tesseract at the documented host paths, set `KAVACH_OCR_TESSDATA_DIR` to the absolute local language-data directory and optionally set `KAVACH_OCR_LANGUAGE`, such as `eng`. Image-only pages contain a bounded local OCR path. Qualified extraction rejects ambiguous raster and text layers when OCR is enabled and rejects the tested non-rendered, zero-opacity and off-page text. The path does not certify every PDF graphics or layout technique. Unsupported or unprocessable sources are rejected before provider dispatch.

## Review a document with Codex

The document summary accepts one local file and applies the task on the incoming high-assurance credential. The existing UTF-8 text, Markdown, single-record CSV, text DOCX and qualified PDF parsers apply. Local mode returns the deterministic result without starting a model. A missing, conflicting, or ambiguous fact returns HTTP 422. Resolve it in the local source before preparing a new submission. The summary endpoint does not retain the original file or extracted text in the review queue.

Enable Codex on a connected Linux host with Bubblewrap and a trusted native Codex executable. Supply a file-backed Codex login owned by the gateway account, with mode `0600`. Sign in separately using Codex's normal login flow.

Set `KAVACH_CODEX_DISCLOSURE_FILE` to an operator-managed JSON file. The default policy grants neither masked-text release nor typed-field release. Enable only the release paths your site permits. This example allows reviewed masked text, and authorizes the two exact facts required for a banking payment summary.

```json
{
  "schema_version": 1,
  "reviewed_masked_text": true,
  "document_fields": {"banking": {"payment-summary": ["currency", "proposed_payment"]}}
}
```

Each typed task requires permission for every field it needs. A partial grant keeps that task local. A named review is still required for every cloud dispatch. Restart after changing the disclosure file and prepare new reviews under that policy.

```sh
export KAVACH_CODEX_MODEL=gpt-6.1-terra
export KAVACH_CODEX_EXECUTABLE=/absolute/path/to/codex
export KAVACH_CODEX_AUTH_FILE=/absolute/path/to/auth.json
export KAVACH_CODEX_DISCLOSURE_FILE=/absolute/path/to/disclosure.json
.venv/bin/python -m kavach_prerouter --port 3916
```

Use the existing signing key and live ledger. Issue two scoped credentials to distinct people. Match the tenant, matter, session, domain, task, and application (when assigned) on both.

```sh
.venv/bin/python -m kavach_prerouter.operator issue \
  --signing-key "$KAVACH_GATEWAY_SIGNING_KEY_FILE" --revocations "$KAVACH_REVOCATION_DB" \
  --tenant local-bank --matter credit-case --session first-review --domain banking \
  --task payment-summary --policy CLOUD_ALLOWED --actor analyst --capability submit --output kavach-data/cloud-submitter.token
.venv/bin/python -m kavach_prerouter.operator issue \
  --signing-key "$KAVACH_GATEWAY_SIGNING_KEY_FILE" --revocations "$KAVACH_REVOCATION_DB" \
  --tenant local-bank --matter credit-case --session first-review --domain banking \
  --task payment-summary --policy CLOUD_ALLOWED --actor approver --capability review --output kavach-data/cloud-reviewer.token
```

```sh
.venv/bin/python -m kavach_prerouter --submit-document record.txt --token-file kavach-data/cloud-submitter.token --review-with-codex
# Set review_id to the opaque review ID returned above.
.venv/bin/python -m kavach_prerouter.reviewer --token-file kavach-data/cloud-reviewer.token "$review_id" prepare --version 1
# Inspect provider_bytes_utf8, model, and destination. Use the returned version and SHA-256.
.venv/bin/python -m kavach_prerouter.reviewer --token-file kavach-data/cloud-reviewer.token "$review_id" approve --version "$version" --sha256 "$digest"
.venv/bin/python -m kavach_prerouter.reviewer --token-file kavach-data/cloud-submitter.token "$review_id" codex-dispatch --version "$version" --sha256 "$digest"
```

The reviewed bytes are exactly the HTTPS request body Kavach will send. The body contains fixed instructions, a random task ID, and the typed facts required by the task. Codex runs in a disposable workspace with tools disabled and submits its invocation to a one-use loopback relay. The relay checks the model and prompt, omits Codex's extra session metadata, and sends the approved JSON to the bound HTTPS endpoint with redirects disabled. The gateway keeps provider credentials outside the Codex process and discards CLI progress and raw output. The caller receives the independently checked answer. The gateway uses a direct HTTPS connection and ignores inherited proxy settings.

A failed invocation spends its approval. A login file or executable change requires a gateway restart and a fresh review. Local mode is the default and continues to use the CLI command without `--review-with-codex`.

## Send a masked prompt or document through Codex

With `reviewed_masked_text` enabled, submit one English prompt from a local file. The optional declarations file is a JSON array of literals that must be masked, such as `["Maya Redwood"]`. The detector also protects recognized identifiers and supported dates, times and rupee amounts. The reviewer checks the resulting text before release. Coverage of unmarked sensitive prose remains subject to the English privacy gate.

```sh
.venv/bin/python -m kavach_prerouter --submit-prompt kavach-data/prompt.txt \
  --token-file kavach-data/cloud-submitter.token --sensitive-values-file kavach-data/sensitive.json
```

To summarize a document using masked text, use `--submit-document record.txt --mask-with-codex` with the same submit credential. Kavach extracts one document locally using the existing bounded parser and sends the reviewed text body. Filenames and file bytes stay local. Each text submission is limited to 64 KiB before and after masking. The local review record encrypts the original text so an authorized reviewer can compare it with the staged body. A reviewer credential with `reveal` can use `inspect --show-source` locally.

Use the same `prepare`, `approve` and `codex-dispatch` commands above. A submitter credential with `reveal` can restore known placeholders locally. A submitter without `reveal` gets the masked reply. A mismatched or malformed token rejects the reply. An expired mapping leaves the reply masked with `masked_unavailable`. Kavach redacts newly detected private values in the model reply before restoring any approved tokens. Each new submission gets fresh tokens. Restored replies are returned to the local caller, and any resubmission through Kavach receives a fresh privacy check. The connected workflow uses a single turn without agent tools or background forwarding.

## Key custody

Create a wrapped storage-key file from an existing private key with `python -m kavach_prerouter.operator wrap-storage-key --storage-key STORAGE --wrapping-key CUSTODIAN --output ENVELOPE`. Set `KAVACH_STORAGE_KEY_FILE` to the envelope and `KAVACH_STORAGE_KEY_WRAPPING_FILE` to the private custodian key. Keep the two custody files under separate site controls. Existing ciphertext and lookup bindings survive the wrapping change. Vault lifecycle commands accept `--wrapping-key` and compatible rotation and recovery wrapping-key options. Hardware custody and remote deployment require site qualification.

## Development checks and evaluation tools

Use `python -m pytest -q tests/test_protocol.py tests/test_security.py tests/test_structural_packs.py tests/test_response_policy.py tests/test_task_result.py` for fast feedback on the common gateway paths. CI runs three non-overlapping pytest shards and acceptance checks in parallel, then gates the original required check on every lane. A full `python -m pytest -q` remains the local release check.

Use `python -m evaluation.industry_dashboard --baseline BASELINE.json --candidate CANDIDATE.json --output REPORT.html` for a local comparison of a shared fictional corpus. The report includes case counts and measured outcomes. The Node 24 loopback adapter at `evaluation/node_gateway_client.mjs` uses the same chat endpoint as the OpenAI-compatible Python client.
