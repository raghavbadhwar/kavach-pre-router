# Independent gateway design

[The release goal](../../../CLOUD_CODEX_GOAL.md) defines the required surfaces and acceptance. The gateway is a loopback Python 3.12 service. The workbench calls its OpenAI-compatible interface, keeps the tender arithmetic and evidence replay, and owns the analyst and manager approval flow.

## Request and data ownership

1. Authenticate the caller and derive its tenant, matter and session. Validate the endpoint's complete supported input shape and reject fields that have no masking rule before calling a provider.
2. Use the pinned MaskFlow India recognizers in patterns-only mode. Keep one encrypted SQLite mapping store with scoped reads, writes and expiry. Commit the mappings before sending transformed fields or files so a resumed process can restore them.
3. Enforce destination policy in the same sender for every attempt. Route custom dossiers to the local provider. An explicitly approved synthetic hosted request uses the workbench's restricted evidence projection.
4. Apply restoration only within the authenticated scope. Decode streamed events before buffering partial placeholders, and accumulate serialized tool arguments before parsing and restoration.
5. Upload freshly transformed content in supported document formats and mask filenames. Keep file IDs, references and retrieval bound to the same authenticated scope. Document the distinction between original retrieval and the upstream representation.

## Dependency choices

| Area | First release | Revisit when |
| --- | --- | --- |
| Detection | Pinned MaskFlow recognition and synthetic fixture gates | A measured corpus gap justifies enabling Presidio recognizers or evaluating local NER |
| Persistence | Local SQLite with application-level authenticated encryption | Multi-host state or observed locking pressure justifies a service such as Redis |
| Files | Strict UTF-8 text, Markdown and CSV. Bounded pypdf extraction for text-based PDF | Scanned documents justify a renderer, OCR language data and an accuracy corpus |
| Destination policy | Typed, deterministic policy at the outbound sender | Independent policy distribution across multiple services justifies an engine such as OPA or Cedar |
| Providers | Separate loopback synthetic providers for acceptance | A separately installed local model can supplement the protocol tests for a specific backend |

See [reuse findings](../../../REUSE.md) and [third-party notices](../../THIRD_PARTY_NOTICES.md) for dependency evidence. The synthetic acceptance suite requires no model weights or provider account.
