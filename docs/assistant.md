# Kavach assistant

The `kavach-private` model serves English text through the CLI, Chat Completions, Responses, and a prompt-only MCP tool.

| Layer | Implemented behavior | Check |
| --- | --- | --- |
| V1 | Mask the task and document locally, send once per HTTP request, validate the reply, and restore permitted placeholders | Compare the fictional provider capture with the SDK answer |
| V2 | Restrict applications, model, destination and public wording. Mask private fields. Optionally require a local privacy assessment | Exercise held, malformed, expired, changed-policy and wrong-scope requests |
| V3 | Recheck conversation history and named tool calls, buffer text streams, and give agents submit-only credentials | Replay across users and verify the CLI, MCP and SDK paths |
| V4 | Check outgoing OpenRouter bytes and sign checked exchanges. Optionally add English entity recognition, expiring corrections and typed aliases | Compare the signed digests with captured bytes and reject a changed alias |
| V5 | Detect additional English identifiers and labeled fields, select a pinned detector, and route one trusted SDK command | Run the [evaluation](privacy-core-v5.md) and [command preflight](connect.md) |
| V6–7 | Add English profile and context recognition, selective GLiNER checks and a faster loopback CLI | [V7 test results](privacy-core-v7.md) |
| V8 | Protect declared values on one reviewed request, reuse public wording and keep a script open for multiple prompts | [Private drafts](private-drafts.md) and [V8 tests](privacy-core-v8.md) |

## Run locally

Use the [setup commands](../README.md#try-the-assistant) with Linux x86-64, Python 3.12, Bash, curl and flock. Setup writes keys, policy, revocation ledger, short-lived credentials, a virtual environment and a launcher under `kavach-data/assist`. Choose a private directory with `--data-dir`. Setup preserves the keys and policy on rerun and revokes the previous credentials. Restart the gateway after a policy change. The MCP process reloads the private credential file before each call. Other long-lived clients must refresh their credentials after rotation.

The default install stages approximately 515 MB of [pinned weights, runtime and licenses](../evaluation/qualification/model-assets.json) plus Python dependencies. The launcher verifies the assets at startup and starts llama.cpp on loopback. The small Qwen2.5 model handles local generation. It can omit or change placeholders. Kavach rejects unknown placeholders, and restores only those present in the submitted context. A restored answer still needs factual review.

```sh
KAVACH=./kavach-data/assist/kavach
printf '%s\n' 'Draft a reminder for avery.fixture@example.invalid.' | "$KAVACH" ask
"$KAVACH" ask --file ./example.txt 'Summarize this document.'
```

Use stdin for sensitive prompts to keep them out of shell history. The assistant extracts UTF-8 text, Markdown, CSV, text PDF and text DOCX locally. Scanned PDF support requires the [configured OCR environment](offline-privacy-operations.md). The combined input limit is 64 KiB across at most 24 messages, with a 2 MiB original file limit and a 16 KiB document instruction limit. The selected model may have a smaller context window.

The managed runtime waits up to 90 seconds for a provider read by default. This accommodates buffered CPU generation on a busy host. The CLI and MCP client use a 100-second read timeout. The gateway checks the complete reply before displaying any text.

For an existing OpenAI-compatible local server, use `./setup-kavach.sh --external-local`, set `local_model` in the private policy to its model ID, and export `KAVACH_LOCAL_URL` as its loopback origin before starting the gateway. For offline provisioning, stage locked wheels for the target platform and the four verified model assets in advance. Place the assets in the data directory's `assets/` folder and set `KAVACH_WHEELHOUSE` to the absolute wheel directory. The installer then uses pip in no-index mode and verifies the staged assets. Follow the [signed transfer procedure](../evaluation/qualification/offline-operator.md) for site acceptance.

### Check calculations

An ordinary `ask` request can produce a fluent but wrong total, deadline or appointment time. For supported calculations, use the [high-assurance gateway](offline-privacy-operations.md#verify-amounts-and-dates) with a credential for the exact task. A local document summary computes the result without model inference. The scoped Chat Completions route sends the required facts to a permitted model and checks the result locally. Inspect `kavach_verification` to see whether the model agreed or Kavach corrected it. Verify that the input fields and units are right in either case.

For repeated letters with amount changes, [private drafts](private-drafts.md) compute the difference and percentage on the client.

## Repeated requests from a script

For an agent or application, keep one `kavach pipe` process open. Send one UTF-8 JSON object with just a `prompt` string per line. Read one output line with an `answer` string before submitting the next. The launcher uses the submit-only agent credential and requires a masked reply.

```sh
printf '%s\n' '{"prompt":"Confirm 24 parcels."}' '{"prompt":"List two pickup options."}' |
  ./kavach-data/assist/kavach pipe
```

Use `kavach ask --jsonl` only in a trusted human session. It can return restored private data. Neither command accepts files in this mode. Each prompt has a 64 KiB limit, and its encoded JSON line including the newline must fit in 128 KiB.

The client flushes each result, reads the current credential for each request and stops on the first error. Check the exit code. Previous lines may already have completed and the failing line may already have reached a provider. There is no automatic retry. Requests carry no implicit conversation history. Configured context memory and normal destination policy still apply.

For recurring correspondence use [local drafts](private-drafts.md). They can reuse the same public wording without making repeated provider calls.

## V5 detection and integration

V5 adds masking of English phone and SSN formats, groupings of financial credentials, and labeled values in Markdown, JSON and delimited tables. Eight-digit declared accounts support equivalent separators. Some unlabeled numbers and public field names can be masked. Irregular tables, ambiguous prose and embedded files still need inspection.

Use [connect](connect.md) to configure a trusted child process. An agent that can open its own provider connections needs additional OS or network isolation. MCP registration alone cannot enforce that boundary. Keep untrusted processes away from the launcher's keys and human credential.

Select the [local detector](local-ner.md) using the installer. To require one specific detector, add `"ner_profile": "compact"`, `"ner_profile": "gliner"` or `"ner_profile": "standard"` to the private policy. Restart the gateway. Missing or mismatched assets stop startup. Model changes alter the policy digest and require resubmission of pending reviews.

## V4 privacy controls

Add these optional top-level fields to the private policy and restart the gateway. Omitted booleans are false. A fresh managed installation explicitly enables `local_semantic_aliases`. Setup preserves existing policies. Test each change on fictional inputs first.

| Setting | Behavior and tradeoff |
| --- | --- |
| `private_fields` | [Name private fields](#protect-values-by-field-name) once. The current task supplies the values. |
| `private_terms` | Always mask these literal phrases. Short terms also match inside longer words. |
| `hold_terms` | Hold messages containing these phrases, even on the reviewed route. |
| `detection_cache_seconds` | Optionally [reuse compact input offsets](#speed-up-repeated-history) for the same credential. Disabled by default. |
| `local_semantic_aliases` | Send shorter typed references to the local model. This option has no effect on either OpenRouter route. The agent still gets opaque vault tokens. |
| `ner` | Require the [pinned English detector](local-ner.md) for input and generated text. Setting `KAVACH_ASSIST_NER_DIR` also enables it. Unavailable assets stop startup. Inference adds CPU time and can mask public names. |
| `context_memory` | Collect terms across the current task and document, then keep up to 128 encrypted terms across requests within the same scope, application, actor and policy. The vault lifetime defaults to 1,800 seconds. Reading a term does not renew it. Matching is literal and case-insensitive. |
| `semantic_aliases` | Expose heuristic categories such as `[EMAIL_1_1234abcd]` on the provider wire. A category reveals some information and can be wrong. Only issued aliases can be decoded. The agent still gets opaque vault tokens. |
| `ordered_reply` | Require the exact placeholder sequence across all messages for a text reply. Useful for copying and transcription. Summaries often omit tokens and will fail. Tool calls are disabled in this mode. |
| `decider_threshold` | Set a minimum from 0.90 to 1 when `decider` is enabled. Risk cues and tool output raise the minimum. See [calibration](../evaluation/privacy-decider-calibration.md). |

The final OpenRouter check looks for residual identifiers, credentials, malformed tokens and configured private terms. A match stops dispatch. It cannot recognize every sensitive fact. No model can override the policy. The separate reviewed Codex relay retains its own controls.

For text replies, `kavach_verification.placeholders` reports counts, omissions, additions and whether the sequence was preserved. An unchanged sequence cannot prove the model assigned the right role or fact to each person. The [signed receipt](assistant-disclosure-receipts.md) covers the checked masked answer before any authorized restoration.

### Protect values by field name

When you know the field names in advance, add `private_fields` to the private `policy.json`. Here is a complete example for a local installation. The policy stays on the gateway. Use public field names.

```json
{
  "schema_version": 1,
  "applications": ["personal"],
  "local_model": "kavach-local",
  "local_semantic_aliases": true,
  "private_fields": ["Care pathway", "Matter alias", "Trial lot"]
}
```

Suppose the document says `Trial lot: pinebrook` and the instruction says `Check PINEBROOK.` Kavach collects the values before masking either part. It masks both spellings. A new value paired with that field in the next document gets the same treatment. This rule alone writes no cross-request memory. The independent `context_memory` setting can still learn terms from other recognizers.

- Use short English labels of up to four words. Spaces, hyphens, underscores and common camel case normalize together. Do not register both `trialLot` and `Trial lot`.
- Use one scalar per line, quoted JSON string properties, or rectangular CSV, tab-separated and Markdown tables with at least two columns. A plain unquoted line protects everything after its assignment. Use a blank line to end a table. Nested objects and lists under a configured label can stop submission.
- The limits are 128 distinct policy labels, 128 request spellings and 512 characters per extracted value. The document and gateway limits still apply. Some JSON and CSV escapes require two spellings.
- A label is a recognition rule. Missing and renamed columns, unrecognized formats, paraphrases and changed spellings can still expose information. Use [explicit CSV selection](#choose-which-csv-columns-can-be-reviewed) for a required column and inspect the exact proposed body. If the name of a column is itself confidential, omit it or mask the name separately.

For the reviewed route, only the encrypted task source keeps the extra terms for checking the answer. A model that writes a matching literal gets that text redacted. Only a valid token from the approved request can be restored with reveal permission. Upgrading to V8 invalidates pending assistant reviews. Resubmit from the source and inspect the new preview before approval.

### Speed up repeated history

Keep one client running with [JSON Lines](#repeated-requests-from-a-script). When clients repeatedly submit identical conversation turns, an operator may also add `"detection_cache_seconds": 30` with the compact profile. Set it to 0 or omit it to disable cross-request reuse. Only integer values from 1 through 60 enable it. The vault lifetime caps that interval.

The in-process cache stores keyed fingerprints, expiration times and character offsets. Entries are scoped to the loaded assistant, authenticated identity and individual credential. It keeps up to 256 inputs with up to 128 spans apiece. The oldest entries leave first. Expiration uses a monotonic clock. Hits cannot extend the interval and the next lookup discards expired entries. A restart clears the cache.

Only compact input inference can be reused. Policy checks, vault work, manual review and generated answers are independent. Identical inputs may have observable timing differences. Leave reuse off if even that signal is unacceptable.

## Authorize automatic cloud requests

Use a separate private directory for this example. Run `./setup-kavach.sh --cloud --data-dir kavach-data/connected`. The command issues cloud-scoped credentials. The initial policy denies cloud traffic. An operator must add a matching model, provider, application and approved templates in `kavach-data/connected/policy.json`. This example uses illustrative provider IDs. Select an actual endpoint that supports the required data policy.

```json
{
  "schema_version": 1,
  "local_model": "kavach-local",
  "applications": ["personal"],
  "private_terms": ["Project Orchid"],
  "hold_terms": ["privileged"],
  "tools": ["lookup"],
  "decider": false,
  "cloud": {
    "applications": ["personal"],
    "provider": "example",
    "model": "example/fixture",
    "templates": [
      "Draft a note for {private} about {private}.",
      "Make it shorter.",
      "Summarize this.",
      "Contact: {private}",
      "Lookup {private}",
      "Status: {private}"
    ]
  }
}
```

```sh
export KAVACH_OPENROUTER_KEY_FILE=/private/openrouter.key
export KAVACH_OPENROUTER_PROVIDER=example
export KAVACH_OPENROUTER_MODEL=example/fixture
./kavach-data/connected/kavach serve
```

Use owner-only mode 0600 on the policy and raw API key file. The transport targets OpenRouter Chat Completions over HTTPS. It pins the configured provider, requests zero data retention, denies provider data collection, disables fallback and sends `store: false`. The hosting agreement and endpoint availability are external dependencies. The launcher uses the model configured by the operator. SDK callers request the alias `kavach-private`. Renew the connected credentials using the same directory with `--no-install --cloud`.

From a second terminal, try `./kavach-data/connected/kavach ask 'Draft a note for Saffron Elm about USD 28471.'`. Both field values become opaque tokens. The model sees the approved surrounding text. Keep public literals and tool names free of secrets. Templates match case, whitespace and punctuation exactly. Each field must be nonempty. Use distinct literal separators. The gateway compares the final public portions of each masked input with the allowed templates. Document instructions and extracted text are checked independently. If the cloud needs a fact for calculation, hiding it in a slot will remove its utility. Use the local verifier or the [reviewed task projection](offline-privacy-operations.md#review-a-document-with-codex) for that work.

A 422 `privacy_review_required` stops the request before cloud dispatch. It creates no review record. Free-form releases use an explicit submission below or the separately configured [reviewed Codex workflow](offline-privacy-operations.md#send-a-masked-prompt-or-document-through-codex). Each new client attempt is a separate request. Set SDK retries to zero to avoid duplicate inference.

The optional `decider` flag requires a loopback `KAVACH_DECIDER_URL` serving the Decisions API for `pplx-decider-flash-v1.2`. This separate runtime receives masked context only after static checks pass. A missing answer, abstention, malformed probabilities, risk finding or score below 0.90 for the safe choice holds the request. The threshold is experimental. The assessment can only restrict an existing permission. The workbench's disposition adviser continues to use its original evidence contract.

## Review a free-form OpenRouter request

To allow manual review, set `"reviewed_text": true` inside the `cloud` object and restart the gateway. Set `"templates": []` for review-only operation. The provider, model and application must still match. This option is disabled by default. The standard Chat, Responses and MCP paths always enforce the automatic template policy.

The following example uses the cloud directory above. A trusted operator issues a short-lived credential for a different reviewer and delivers it privately. Keep the signing key and human credential inaccessible to the reviewer and to agents. On a shared host use separate accounts and a client installation for the reviewer.

```sh
D="$PWD/kavach-data/connected"
K="$D/kavach"
"$D/.venv/bin/python" -m kavach_prerouter.operator issue \
  --tenant local --matter default --session default --domain privacy --task assist \
  --actor reviewer --application personal --policy CLOUD_ALLOWED --capability review --ttl 900 \
  --signing-key "$D/signing-key" --revocations "$D/revocations.sqlite" --output /private/reviewer.token
```

1. The submitter runs `"$K" submit --file ./example.txt 'Summarize the delivery schedule.'` or pipes a prompt into `"$K" submit`. Kavach stores an encrypted local review and returns its ID and version. There is no cloud call.
2. The separate reviewer runs `"$K" review --token-file /private/reviewer.token "$ID" prepare --version 1`. Check the destination, model and the entire `provider_bytes_utf8`. If the masking misses anything or removes too much, stop and request a corrected submission. The proposal is immutable.
3. With the returned version and SHA-256 digest, the reviewer runs `"$K" review --token-file /private/reviewer.token "$ID" approve --version "$VERSION" --sha256 "$DIGEST"`.
4. The original submitter runs `"$K" dispatch "$ID" --version "$VERSION" --sha256 "$DIGEST"`. Kavach consumes the approval before the attempt. A decision-model veto, changed serialization or failed provider request cannot trigger an automatic retry. Verified answers follow the submitter’s reveal permission.

The automatic hold terms also block manual submission. Keep confidential project names and business terms in `private_terms`. The English recognizers mask selected credentials, names, codenames and sensitive events. An event can hide its whole clause, including useful details. They can miss unfamiliar language. Never approve a proposal on the strength of the placeholder count alone.

### Choose which CSV columns can be reviewed

Suppose a spreadsheet contains `Recipient`, `Parcels`, `Street` and `Notes`. To compare quantities, the model needs the numbers and a way to distinguish recipients. The client can drop the addresses and notes before it sends anything to the gateway.

```sh
"$K" submit --file deliveries.csv --share-column Parcels --mask-column Recipient \
  'List the contacts in descending order of parcel count.'
```

| Column | Local gateway receives | Reviewer can see in the proposed provider body |
| --- | --- | --- |
| Recipient | The original value and a request to mask every occurrence | An opaque placeholder for the value |
| Parcels | The selected quantity | The quantity if normal policy permits |
| Street and Notes | Neither column | Neither column |

Repeat either option to select more columns. The first selection excludes **every unselected column**, including its header. Without either flag the standard file submission sends the whole source to the local gateway. Selected headers are visible to the model unless separately masked. Only use public headers. Omission is by column, so check for duplicate information inside the prompt and shared cells. Verify which facts belong to which person in the model's answer.

Use a rectangular UTF-8 CSV with distinct nonempty headers, exact case and at least one row. The selected columns retain input order. The client writes standard CSV quoting and CRLF line endings. A missing header, a duplicate selection, a blank private value or a limit violation stops submission. The gateway may hold a table for other checks. The [value limits](#protect-values-you-already-know) apply across all selected private cells and any additional declaration file. Escaped quotation marks can require two spellings. The selected table and prompt must fit in 64 KiB before and after masking.

This is a local CLI option on a reviewed request. It does not change the automatic provider policy. If the task only needs a letter, [keep the entire spreadsheet local](private-drafts.md#reuse-wording-with-a-spreadsheet).

### Protect values you already know

For this submission only, add a private JSON file containing literal strings. Use a new file with mode 0600. Keep the file, the source and the preview off shared terminals and out of agent logs.

```sh
umask 077
D=$(mktemp -d)
printf '%s\n' '["Juniper","Copper"]' > "$D/terms.json"
printf '%s\n' 'Draft a handover from Juniper to Copper for 24 parcels.' |
  "$K" submit --sensitive-values-file "$D/terms.json"
```

The file can contain up to 64 nonblank values of at most 256 characters each within 16 KiB. Every value must occur in the prompt or extracted document. Kavach protects all case-insensitive literal matches, including overlaps. A missing value stops submission. Short strings can hide parts of unrelated words. Format variants, paraphrases and data outside the extracted text need separate handling.

Combine the flag with `--file` for a document. API clients post `sensitive_values` as a JSON array on the review request or as a JSON-encoded form field on the multipart review. The final proposal still needs independent inspection and approval. The same declarations apply when checking newly generated text in the answer to this request. To keep a term across requests, use the operator policy or the correction procedure below.

### Correct a missed phrase

With `context_memory` enabled, a different reviewer with both `review` and `reveal` can retire a pending proposal. Save a JSON array of 1–16 exact source phrases, each 3–256 characters, in a private mode-0600 file. Use the current review version.

```sh
"$K" review --token-file /private/reviewer.token "$ID" correct \
  --version "$VERSION" --terms-file /private/terms.json
```

This calls `POST /internal/v1/reviews/{id}/correct`. The old review becomes terminal. Submit a fresh request and inspect the new bytes. The correction adds local masking terms for the original actor. It never approves a release or trains a model. Remove the private terms file when finished.

## Connect an agent

[Register a local MCP tool](agent-setup.md) or configure it manually below. Registration does not intercept the host's other traffic.

Use this stdio configuration with an absolute path to the generated launcher. The host must restrict an untrusted agent's filesystem access to the client and its submit-only credential. The single-user bootstrap directory also holds the operator's keys and human credential. For an isolated agent account, run `python -m kavach_prerouter.client mcp --token-file /private/agent.token` from a client installation with only that credential available.

```json
{
  "mcpServers": {
    "kavach": {
      "command": "/absolute/path/to/kavach-data/assist/kavach",
      "args": ["mcp"]
    }
  }
}
```

The only MCP tool, `kavach_ask`, accepts a string `prompt`. Route the agent's model calls through Kavach to cover those calls. Independent network requests and MCP hosts that send source material to other providers fall outside the gateway.

```python
from pathlib import Path
from openai import OpenAI

client = OpenAI(
    base_url="http://127.0.0.1:3916/v1",
    api_key=Path("kavach-data/assist/agent.token").read_text().strip(),
    max_retries=0,
)
response = client.responses.create(
    model="kavach-private",
    input="Repeat this contact exactly: avery.fixture@example.invalid",
)
print(response.output_text)
```

- Chat takes text messages. Responses accepts a string or text messages. The gateway converts both to Chat for the provider. Text streaming is buffered until the response passes validation. The client supplies history each turn. Provider-managed conversation IDs are rejected.
- Reuse the same authenticated application, tenant, matter, session, actor, policy and destination. Cloud assistant history must exactly match a checked reply to the same conversation prefix. Kavach recovers the masked version from encrypted local storage. It rejects changed, expired and foreign replies. Return only role and content when replaying an assistant text message.
- Non-streaming Chat supports an operator-allowed function with the exact schema below. Only submit-only clients can request tools. Each call has one string value, one call per assistant message, and one matching tool result. The gateway remaps IDs, validates arguments and masks the result before its next dispatch. Cloud arguments and results must also fit the templates. The application owns tool execution and authorization.

```json
{"type":"function","function":{"name":"lookup","parameters":{"type":"object","properties":{"value":{"type":"string"}},"required":["value"],"additionalProperties":false}}}
```

The local recognizers cover selected identifiers and contextual patterns. They can miss unlabelled facts. The automatic cloud path depends on the approved literals and private slots, with the model's own previously checked replies permitted for the bound conversation. Broader English accuracy and live provider qualification require separate evidence.

## Handling a cloud privacy hold

If the reviewed request returns HTTP 422 with `egress_privacy_hold`, the
final check found material that may still be sensitive. Signals include
credential declarations, private-key headers, exposed identifier fields
and digits joined to a placeholder. The check does not report the original
value in errors. Review the source locally. Include each entire identifier
in `sensitive_values` when resubmitting the review, or use a trusted local
workflow. Prepare the new request and check its exact bytes before approval.
Avoid automatic retries or changing providers to clear the hold.

The check cannot recognize every sensitive fact. A successful check alone
does not establish that disclosure is safe.
