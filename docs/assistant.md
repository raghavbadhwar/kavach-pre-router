# Kavach assistant

The `kavach-private` model serves English text through the CLI, Chat Completions, Responses, and a prompt-only MCP tool.

| Layer | Implemented behavior | Check |
| --- | --- | --- |
| V1 | Mask the task and document locally, send once per HTTP request, validate the reply, and restore permitted placeholders | Compare the fictional provider capture with the SDK answer |
| V2 | Restrict applications, model, destination and public wording. Mask private fields. Optionally require a local privacy assessment | Exercise held, malformed, expired, changed-policy and wrong-scope requests |
| V3 | Recheck conversation history and named tool calls, buffer text streams, and give agents submit-only credentials | Replay across users and verify the CLI, MCP and SDK paths |
| V4 | Check outgoing OpenRouter bytes and sign checked exchanges. Optionally add English entity recognition, expiring corrections and typed aliases | Compare the signed digests with captured bytes and reject a changed alias |
| V5 | Detect additional English identifiers and labeled fields, select a pinned detector, and route one trusted SDK command | Run the [evaluation](privacy-core-v5.md) and [command preflight](connect.md) |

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

## V5 detection and integration

V5 adds masking of English phone and SSN formats, groupings of financial credentials, and labeled values in Markdown, JSON and delimited tables. Eight-digit declared accounts support equivalent separators. Some unlabeled numbers and public field names can be masked. Irregular tables, ambiguous prose and embedded files still need inspection.

Use [connect](connect.md) to configure a trusted child process. An agent that can open its own provider connections needs additional OS or network isolation. MCP registration alone cannot enforce that boundary. Keep untrusted processes away from the launcher's keys and human credential.

Select the [local detector](local-ner.md) using the installer. To require one specific detector, add `"ner_profile": "compact"`, `"ner_profile": "gliner"` or `"ner_profile": "standard"` to the private policy. Restart the gateway. Missing or mismatched assets stop startup. Model changes alter the policy digest and require resubmission of pending reviews.

## V4 privacy controls

Add these optional top-level fields to the private policy and restart the gateway. Each boolean defaults to false. Test each change on fictional inputs first.

| Setting | Behavior and tradeoff |
| --- | --- |
| `ner` | Require the [pinned English detector](local-ner.md) for input and generated text. Setting `KAVACH_ASSIST_NER_DIR` also enables it. Unavailable assets stop startup. Inference adds CPU time and can mask public names. |
| `context_memory` | Collect terms across the current task and document, then keep up to 128 encrypted terms across requests within the same scope, application, actor and policy. The vault lifetime defaults to 1,800 seconds. Reading a term does not renew it. Matching is literal and case-insensitive. |
| `semantic_aliases` | Expose heuristic categories such as `[EMAIL_1_1234abcd]` on the provider wire. A category reveals some information and can be wrong. Only issued aliases can be decoded. The agent still gets opaque vault tokens. |
| `ordered_reply` | Require the exact placeholder sequence across all messages for a text reply. Useful for copying and transcription. Summaries often omit tokens and will fail. Tool calls are disabled in this mode. |
| `decider_threshold` | Set a minimum from 0.90 to 1 when `decider` is enabled. Risk cues and tool output raise the minimum. See [calibration](../evaluation/privacy-decider-calibration.md). |

The final OpenRouter check looks for residual identifiers, credentials, malformed tokens and configured private terms. A match stops dispatch. It cannot recognize every sensitive fact. No model can override the policy. The separate reviewed Codex relay retains its own controls.

For text replies, `kavach_verification.placeholders` reports counts, omissions, additions and whether the sequence was preserved. An unchanged sequence cannot prove the model assigned the right role or fact to each person. The [signed receipt](assistant-disclosure-receipts.md) covers the checked masked answer before any authorized restoration.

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
