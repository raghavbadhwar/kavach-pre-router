# Optional model integrations

[Back to ClearVault](../README.md)

The default demonstration does not require a model runtime or API key. These integrations are optional. Keep keys server-side; never commit credentials. Only enable hosted integrations after the appropriate data-handling agreement and operational controls have been verified.

## Configuration at a glance

| Mode | Prerequisite |
| :--- | :--- |
| Deterministic only | No environment configuration required |
| Local Ollama | Loopback runtime and installed model IDs |
| Local Decider | Supported local runtime on loopback port 8080 |
| Hosted Decider / frontier gateway | Cloud-allowed policy, explicit approval, applicable agreement and credentials |
| Codex CLI demo | Cloud-allowed policy, built-in synthetic fixture and explicit demo flag |

## Perplexity Decider

ClearVault uses Decider as a typed adviser after deterministic verification. Its request contains opaque evidence handles, statuses, unit categories, and counts. It contains no raw document text, original identifiers, source quotes, or exact financial amounts. Decisions below an illustrative 0.75 top-probability threshold abstain. The application binds citations to local evidence and keeps model advice separate from its deterministic hold and human release controls.

- **Local**. Run [Decider for Mac](https://docs.perplexity.ai/docs/decisions/decider-for-mac) on a supported machine with its default loopback port 8080 and set `KAVACH_DECIDER_MODE=local`. This selects the pinned `pplx-decider-flash-v1.2` model, including under `ONPREM_ONLY`. The [official Q8_0 release](https://huggingface.co/perplexity-ai/pplx-decider-flash-gguf-v1.2/tree/2514d5f0b7fbbe1ee1bfec9ffb5801a60289b4cc) is Apache-2.0. Its 5.16 GB text file is SHA-256 `ffb27ade8976765b0e6943a0b7f5f3fd0f7042d45ad90256a76d608bcd3942c2`. The model is installed by the runtime, outside this repository.
- **Hosted**. Set `KAVACH_DECIDER_MODE=hosted`, `PERPLEXITY_API_KEY`, and `KAVACH_ZDR_APPROVED=true` only after an operator confirms the account agreement covers the [Decisions API](https://docs.perplexity.ai/docs/decisions/decisions) and chosen model. Hosted Decider uses pinned `pplx-decider-flash-v1.3` and runs only under `CLOUD_ALLOWED`. Perplexity documents [account-specific retention](https://docs.perplexity.ai/docs/resources/privacy-security).
- **Fallback**. Set `KAVACH_OLLAMA_PORT` to a loopback Ollama runtime started with cloud features disabled. The optional `KAVACH_LOCAL_DECISION_MODEL` defaults to a preinstalled `qwen3:1.7b`. ClearVault can use this adviser if Decider is unavailable or abstains. The pipeline also works with neither runtime.

## Codex CLI frontier demo

The ClearVault adapter below handles built-in fictional dossiers. The gateway has a separate approval workflow for a single document with task-specific facts. [Gateway Codex review](../../docs/offline-privacy-operations.md#review-a-document-with-codex)

Set `KAVACH_CODEX_DEMO=true` when starting ClearVault. The server uses a recent `codex` executable on PATH and the workstation's existing file-backed ChatGPT CLI login. `KAVACH_CODEX_BIN` and `KAVACH_CODEX_MODEL` can select the installed executable and model. The default model is `gpt-6.2-sol`.

With **Cloud allowed**, the two built-in synthetic dossiers send one batch of three advisory tasks through Codex. **On-prem only** and every custom dossier bypass this adapter. The request contains check statuses, unit categories, counts and opaque evidence IDs. The subprocess runs in a temporary workspace with shell, web, personal plugins and hooks disabled. The server validates the JSON and binds the returned IDs to local evidence. Codex token usage appears in the advisory trace separately from the routing cost estimates.

This route uses the workstation's Codex account allowance. Keep real regulated cases on the on-premises path or a separately qualified ZDR gateway. The CLI route is neither a ZDR attestation nor a source extraction engine.

## Routing and privacy

The model plan assigns 17 routine and three complex tasks under `CLOUD_ALLOWED`. Under `ONPREM_ONLY` all 20 are assigned to the local tier and hosted dispatch is blocked. An Ollama runtime can execute a bounded local triage batch using `KAVACH_INDIC_MODEL` or `KAVACH_ONPREM_MODEL`, respectively. Configure installed model IDs for those tiers. Actual batch status and outbound attempts appear separately from the modeled INR and latency comparison.

An optional OpenAI-compatible frontier gateway requires the server-only `KAVACH_ZDR_CHAT_URL`, `KAVACH_ZDR_MODEL`, `KAVACH_ZDR_API_KEY`, and explicit `KAVACH_ZDR_APPROVED=true`. It receives a closed evidence projection. Redirects are blocked. Configure host-level egress and provider retention independently of application-level routing.

The vault uses pattern matching, an English local named-entity recognizer, and user-specified sensitive names or terms. It masks supported formats and keeps AES-GCM-encrypted mappings in the server process, scoped to tenant, matter, session and expiry. Masked previews can still contain unknown sensitive information. No preview or unrestricted custom content is sent to a hosted model.

## Operator checklist

1. Establish a local baseline with no model settings enabled.
2. Configure a single intended adapter, never hard-code secrets.
3. Test only synthetic dossiers until deployment controls have been independently evaluated.
4. Inspect actual attempts, execution status and adviser abstentions separately from estimated routing metrics.
5. Verify host-level egress and provider retention controls independently. An environment flag alone is not a contractual or technical attestation.

See [security boundaries](../SECURITY.md).
