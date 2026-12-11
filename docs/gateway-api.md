# Gateway API and SDK compatibility

Point OpenAI-compatible clients at the loopback base URL `http://127.0.0.1:3916/v1`. Use a scoped Kavach bearer credential and an operator-allowlisted model. Choose high assurance for closed task projections or structural mode for supported identifier protection. [Gateway setup](offline-privacy-operations.md#run-the-gateway-against-your-local-provider)

An optional [assistant policy](assistant.md) enables the dedicated `privacy/assist` credential and `kavach-private` model. Its Chat, Responses and document contracts are described separately. The table below applies to the original task and structural profiles.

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
| `POST /internal/v1/document-summary` | High-assurance multipart submission for a deterministic local summary |
| `POST /internal/v1/document-summary/codex` | High-assurance multipart submission that creates an immutable review for the connected Codex workflow |
| `POST /internal/v1/codex/prompts` | Reviewed masked text for one prompt or one extracted document, with request-scoped restoration |

Automatic high-assurance Chat and Responses requests take one task source. Use one user message with a single text item or an owned file reference, or submit a string directly to Responses. System, developer, assistant and tool history stays local. Multiple user messages or multiple parts in the user message require local review to select the operative record.

In high assurance, a CSV upload can carry one record with canonical domain field headers, integer rupees or minutes, an ISO date, or a 24-hour clock time. The header `currency,proposed_payment` followed by `INR,7429` supports a payment summary. Additional records or unknown columns require local review. A multipage text PDF is assessed across its extracted pages. Authorized original-file retrieval preserves the uploaded bytes.

Unknown fields, remote media or URLs, provider-native conversation state, unsupported tools, and encrypted or unprocessable PDFs produce explicit errors. Text and structured JSON fields are examined before dispatch. Send identifiers as strings. JSON number literals that match a recognizer are rejected so the tool's numeric schema stays intact. Provider selection and authorization are server-side settings. The public model routes always use the configured local provider. [File lifecycle, OCR and operator policies](offline-privacy-operations.md)

The public SDK routes use the policy-checked local sender. The separately approved Codex workflow uses its own pinned relay. Both disable redirects and ignore inherited environment proxies. Optional adviser modes use local structured Ollama output or the typed Decisions API from a configured loopback runtime. Set `KAVACH_OLLAMA_URL` or `KAVACH_DECIDER_URL` only for an installed local runtime. The simulated external test listener receives explicitly authorized synthetic projections only. The workbench verifier and approval sequence run with advisers off.

## Reviewed assistant requests

With [reviewed OpenRouter enabled](assistant.md#review-a-free-form-openrouter-request), use `POST /internal/v1/assist/reviews` with JSON `{"model":"kavach-private","prompt":"Email Alex Rowan.","sensitive_values":["Alex Rowan"]}`. The literal array is optional. For a document, send multipart `model`, `prompt`, `purpose=assistants` and `file`. Both forms return HTTP 202 and a local review ID. This route accepts one task without conversation history or tools.

A separate reviewer uses the existing prepare and approve endpoints. The submitter posts the approved `version` and `sha256` to `/internal/v1/reviews/{review_id}/assist-dispatch`. The response uses the Chat Completions shape. The gateway matches the final body to the staged bytes, checks policy and restores only eligible placeholders from this request.

## Connected document review

The document summary endpoints use the same multipart `file` and `purpose` fields as file upload. The local route returns the calculated result. The Codex route returns HTTP 202 and a review ID without contacting a hosted provider. A separate reviewer prepares and approves the bound request. The original submitter dispatches the approved version and digest once. [Operator commands and response boundaries](offline-privacy-operations.md#review-a-document-with-codex)

## Reviewed masking through Codex

Use `POST /internal/v1/codex/prompts` with JSON `{"text":"Draft a reminder for Maya Redwood.","sensitive_values":["Maya Redwood"]}`. Omit `sensitive_values` when there are no additional literals to protect. For one document, send multipart `file`, `purpose`, and optionally `sensitive_values` as a JSON array encoded in a form field. The document route requests a summary of the extracted text. The application enforces the site's reviewed-text policy and accepts neither tool definitions nor conversation history on this endpoint.

HTTP 202 returns a review ID. Use the existing prepare, approve and Codex dispatch endpoints. The dispatch response contains `answer` plus a `kavach_verification.state` of `masked`, `restored`, or `masked_unavailable`. These states refer to privacy handling. A free-form answer still needs the caller's review for factual accuracy. [CLI and site setup](offline-privacy-operations.md#send-a-masked-prompt-or-document-through-codex)
