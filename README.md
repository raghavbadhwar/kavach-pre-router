# Kavach

A loopback-only AI dossier workbench for NBFC underwriting and tender review. The bundled dossiers are synthetic. The verification engine runs without network access after dependency installation.

## Run

```sh
npm ci
npm test
npm run typecheck
NEXT_TELEMETRY_DISABLED=1 npm run build
NEXT_TELEMETRY_DISABLED=1 npm start -- --port 3915
```

Open [the local workbench](http://127.0.0.1:3915). The initial policy is **On-prem only**. Select a matter, follow a page/line citation, switch comparison modes, and submit the analyst draft followed by manager sign-off to unlock JSON and print/PDF export. The comparison uses only built-in fixtures and never sends raw input.

## Local pre-router and File #8,412

Start the independent gateway and its local echo provider using the [Kavach Pre-Router instructions](https://github.com/raghavbadhwar/kavach-pre-router). Point the workbench at its loopback base URL and the same mode-`0600` file containing the gateway's 32-byte signing key in hex.

```sh
KAVACH_GATEWAY_URL=http://127.0.0.1:3916 \
KAVACH_GATEWAY_SIGNING_KEY_FILE=/absolute/path/to/gateway.key \
NEXT_TELEMETRY_DISABLED=1 npm start -- --port 3915
```

Use the gateway port from your local launch. In the workbench, select **Tender · File #8,412** and **Verify dossier**. The default `kavach-echo` model gives a **restored** gateway trace when the authorized round trip returns the exact synthetic payload. Open the bid-excess finding to inspect the bid, engineer's estimate, and in-force circular. **All checks** also shows the earlier circular and the maximum allowed bid.

File #8,412 uses integer rupees. The in-force rate of 9,420 basis points applied to ₹100 crore gives ₹94.2 crore allowed. The ₹112 crore bid exceeds that limit by ₹17.8 crore, so the draft is held. Each amount has a page and line citation. The BigInt calculation rounds down to the highest permitted whole rupee. A ₹1 excess is significant. Missing, expired or conflicting rules and fractional-rupee fixture values require review.

The workbench issues short-lived gateway credentials from its signed browser session and server-generated matter ID. Integrated mode sends dossier traffic only to the configured loopback gateway and uses a local policy for that dispatch. Custom dossiers remain on-premises in both modes. The direct advisers described below apply to the standalone workbench.

Leave `KAVACH_ADVISER_MODE` unset for the local demo. Set `local-structured` or `local-decider` only when the gateway has that optional local backend. `synthetic-external` uses the gateway's configured synthetic listener with an explicitly selected **Cloud allowed** policy. Only the closed projection of evidence handles, status, units and counts reaches that path. The verifier and analyst/manager sign-off work when every model is offline.

A CPU-only adviser may need more than the default 12 seconds for a decision. Set `KAVACH_LOCAL_ADVISER_TIMEOUT_SECONDS=45` in the workbench and `KAVACH_PROVIDER_READ_TIMEOUT_SECONDS=45` in the gateway to allow that time. The workbench accepts whole seconds from 1 through 60 for its local adviser. The upper bound matches the lifetime of its signed request credential. The default applies to an absent or invalid setting and to the synthetic hosted adviser.

### Air-gapped workbench profile

Run with the pinned Node 24 toolchain. Set `KAVACH_WORKBENCH_PROFILE=air-gapped`, `KAVACH_WORKBENCH_STATE_DIR` to a private absolute state directory, and `KAVACH_WORKBENCH_STATE_KEY_FILE` to a private file containing a separately generated 32-byte hex key. Preserve the directory and key across restarts. Keep the SQLite store and key on protected local storage and include them in site retention and backup procedures. A matter and its browser session expire after the workbench TTL.

Set `KAVACH_WORKBENCH_APPROVERS_FILE` to a private JSON file with an absolute path and mode `0600`. Set neither of the legacy role-key environment variables when using the file. Each entry has `identity`, `role` (`analyst` or `manager`), and `sha256`, the lowercase SHA-256 of the 64-character personal key string with no trailing newline. Generate each key from 32 random bytes, provision it separately to its named operator, and include at least one operator per role. Identities and key digests must be unique. The audit records the named actor for each approval. Replace the file atomically to rotate or revoke credentials while keeping both roles represented. Existing pilot installations can continue to supply distinct private analyst and manager keys through the environment.

In the **Assigned reviews** panel, a named analyst can verify and assign the selected dossier to a named manager. Both can open their queue from a separate session. The queue exposes identifiers and state. Resuming shows the minimized audit evidence and approvals. Unassigned cases created by earlier installations remain bound to their browser session.

For a site identity source, set `KAVACH_WORKBENCH_IDENTITY_FILE` to a private JSON file with `issuer` and `publicKeyPem`. The workbench verifies short-lived Ed25519 JWT assertions offline with the pinned public key and audience `kavach-workbench`. `sub` must match an active named roster entry. Use numeric `iat` and `exp` with a lifetime of at most five minutes. The roster determines the role. Enter the assertion in the approval field. Atomic replacement of the roster revokes removed identities. A site adapter supplies the signed assertion and handles interactive login.

For optional local advice, point `KAVACH_GATEWAY_URL` at the loopback high-assurance gateway and set `KAVACH_GATEWAY_ADVISER_TOKEN_FILE` to the private credential file issued by the gateway operator with `--capability advise`. Use `KAVACH_ADVISER_MODE=local-structured` or `local-decider` with an installed local backend. The air-gapped workbench sends the closed evidence projection. The deterministic verdict and approval sequence remain available during gateway or model outages.

## Perplexity Decider

Kavach uses Decider as a typed adviser after deterministic verification. Its request contains opaque evidence handles, statuses, unit categories, and counts. It contains no raw document text, original identifiers, source quotes, or exact financial amounts. Decisions below an illustrative 0.75 top-probability threshold abstain. The application binds citations to local evidence and keeps model advice separate from its deterministic hold and human release controls.

- **Local**. Run [Decider for Mac](https://docs.perplexity.ai/docs/decisions/decider-for-mac) on a supported machine with its default loopback port 8080 and set `KAVACH_DECIDER_MODE=local`. This selects the pinned `pplx-decider-flash-v1.2` model, including under `ONPREM_ONLY`. The [official Q8_0 release](https://huggingface.co/perplexity-ai/pplx-decider-flash-gguf-v1.2/tree/2514d5f0b7fbbe1ee1bfec9ffb5801a60289b4cc) is Apache-2.0. Its 5.16 GB text file is SHA-256 `ffb27ade8976765b0e6943a0b7f5f3fd0f7042d45ad90256a76d608bcd3942c2`. The model is installed by the runtime, outside this repository.
- **Hosted**. Set `KAVACH_DECIDER_MODE=hosted`, `PERPLEXITY_API_KEY`, and `KAVACH_ZDR_APPROVED=true` only after an operator confirms the account agreement covers the [Decisions API](https://docs.perplexity.ai/docs/decisions/decisions) and chosen model. Hosted Decider uses pinned `pplx-decider-flash-v1.3` and runs only under `CLOUD_ALLOWED`. Perplexity documents [account-specific retention](https://docs.perplexity.ai/docs/resources/privacy-security).
- **Fallback**. Set `KAVACH_OLLAMA_PORT` to a loopback Ollama runtime started with cloud features disabled. The optional `KAVACH_LOCAL_DECISION_MODEL` defaults to a preinstalled `qwen3:1.7b`. Kavach can use this adviser if Decider is unavailable or abstains. The pipeline also works with neither runtime.

## Codex CLI frontier demo

Set `KAVACH_CODEX_DEMO=true` when starting Kavach. The server uses a recent `codex` executable on PATH and the workstation's existing file-backed ChatGPT CLI login. `KAVACH_CODEX_BIN` and `KAVACH_CODEX_MODEL` can select the installed executable and model. The default model is `gpt-6.2-sol`.

With **Cloud allowed**, the two built-in synthetic dossiers send one batch of three advisory tasks through Codex. **On-prem only** and every custom dossier bypass this adapter. The request contains check statuses, unit categories, counts and opaque evidence IDs. The subprocess runs in a temporary workspace with shell, web, personal plugins and hooks disabled. The server validates the JSON and binds the returned IDs to local evidence. Codex token usage appears in the advisory trace separately from the routing cost estimates.

This route uses the workstation's Codex account allowance. Keep real regulated cases on the on-premises path or a separately qualified ZDR gateway. The CLI route is neither a ZDR attestation nor a source extraction engine.

## Routing and privacy

The model plan assigns 17 routine and three complex tasks under `CLOUD_ALLOWED`. Under `ONPREM_ONLY` all 20 are assigned to the local tier and hosted dispatch is blocked. An Ollama runtime can execute a bounded local triage batch using `KAVACH_INDIC_MODEL` or `KAVACH_ONPREM_MODEL`, respectively. Configure installed model IDs for those tiers. Actual batch status and outbound attempts appear separately from the modeled INR and latency comparison.

An optional OpenAI-compatible frontier gateway requires the server-only `KAVACH_ZDR_CHAT_URL`, `KAVACH_ZDR_MODEL`, `KAVACH_ZDR_API_KEY`, and explicit `KAVACH_ZDR_APPROVED=true`. It receives a closed evidence projection. Redirects are blocked. Configure host-level egress and provider retention independently of application-level routing.

The vault uses pattern matching, an English local named-entity recognizer, and user-specified sensitive names or terms. It masks supported formats and keeps AES-GCM-encrypted mappings in the server process, scoped to tenant, matter, session and expiry. Masked previews can still contain unknown sensitive information. No preview or unrestricted custom content is sent to a hosted model.

## Custom dossiers and rules

Text accepts one document or several separated by a line containing `---`. A form feed starts a new page. JSON accepts:

```json
{
  "title": "Example facility",
  "asOf": "2026-11-23",
  "entities": [{ "kind": "PERSON", "value": "Example Person" }],
  "documents": [
    { "id": "statement", "title": "Bank statement", "pages": [["CFADS=18000000", "DEBT_SERVICE=10000000"]] },
    { "id": "review", "title": "Draft figures", "pages": [["CLAIM DSCR=180"]] }
  ],
  "claims": [{ "id": "DSCR", "source": { "doc": "review", "page": 1, "line": 1, "quote": "CLAIM DSCR=180" } }]
}
```

Source references are one-based. Financial inputs use integer rupees. Ratios use hundredths and percentage claims use basis points. Underwriting checks read `CFADS`, `DEBT_SERVICE`, `DEBT`, `EQUITY`, `GST_TURNOVER`, `REQUESTED_LOAN`, and 12 consecutive `BANK YYYY-MM=amount` entries. Tender checks read `BOQ ITEM quantity x unitRate`. Clause lines use `CLAUSE RULE YYYY-MM-DD=value`. Eligible amendments use `SUPERSEDES previousDocumentId` to form one explicit chronological chain. Supported keys are `COVENANT_CAP` and `CONTINGENCY`. Arbitrary prose has line evidence but requires structured rule inputs for deterministic arithmetic. Direct PDF/OCR ingestion is outside this text/JSON intake.

## Approval and audit

Default demo identities exercise the server sequence. To use separately held local role keys, set both `KAVACH_ANALYST_KEY` and `KAVACH_MANAGER_KEY` to distinct values. A matter is bound to the browser session and expires in 30 minutes. The release records the review conclusion, including a hold where warranted. It doesn't authorize lending or award a tender.

JSON exports contain the canonical input hash, output hash, summarized routing trace, verification statuses, source positions, approvals, timestamp and policy version. Built-in fixtures retain check names and computed values for replay. Custom exports use check and document ordinals. Inspect original evidence in the authorized workbench view. The export carries an unsigned SHA-256 fingerprint over UTF-8 JSON with lexicographically sorted object keys. This local MVP uses in-memory matters and a signed, expiring browser cookie. Enterprise identity, durable audit retention and network-level enforcement require deployment infrastructure.

## Interface provenance

Vercel's [Geist design system](https://vercel.com/geist/introduction) informs the interface. The comparison and verifier filters use native radio groups styled in the workbench. Locally served DM Sans font files come from [Astryx Matcha 0.7.17](https://www.npmjs.com/package/@astryxdesign/theme-matcha/v/0.7.17), with Geist Serif for display and Geist Mono for evidence and numerical comparisons. The model trace and task assignment disclosures adapt [Vercel's AI Elements Task](https://github.com/vercel/ai-elements/blob/ca8be600bfd01b3131f9bf6134b51602a71f4374/packages/elements/src/task.tsx) with a native keyboard-operable trigger. The button adapts [shadcn/ui's registry component](https://github.com/shadcn-ui/ui/blob/055aa6b7837b1808456a24beb4c97a677864aa82/apps/v4/registry/new-york-v4/ui/button.tsx) and imports the narrow Radix Slot package. The document icon is the MIT-licensed [Next.js starter asset](https://github.com/vercel/next.js/blob/v15.5.29/packages/create-next-app/templates/default-tw/js/public/file.svg) and is served locally. License notices are in `licenses/`.
