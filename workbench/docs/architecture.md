# Architecture

[Back to ClearVault](../README.md)

ClearVault is a local, browser-based review workbench. The Next.js server binds to loopback and exposes a same-origin API. A deterministic verification path remains available when every model integration is disabled or unavailable.

## Data flow

```mermaid
flowchart TD
    A["Synthetic fixture or custom text / JSON"] --> B["Schema validation"]
    B --> C["Local source documents"]
    C --> D["Scoped privacy vault"]
    C --> E["Deterministic verification"]
    D --> F["Masked local preview"]
    F --> G["Optional loopback triage"]
    E --> H["Disposition: HOLD or READY_FOR_REVIEW"]
    H --> I["Closed evidence projection"]
    I --> J["Optional local adviser"]
    I --> K{"Hosted advice allowed and configured?"}
    K -->|Yes| L["Optional hosted adviser"]
    K -->|No| M["No hosted dispatch"]
    J --> N["Validate and bind evidence IDs"]
    L --> N
    H --> O["Human review"]
    N -. "Advisory result" .-> O
    O --> P["Analyst then manager"]
    P --> Q["Fingerprint and export"]
```

The verifier works on local source evidence; it does not rely on the privacy vault to remove all sensitive text before verification. Masked previews can contain missed entities, so optional hosted integrations use a different, closed projection.

## Policy modes

| | On-prem only | Cloud allowed |
| :--- | :--- | :--- |
| Default | Yes | No |
| Model routing plan | 20 local assignments | 17 local + 3 frontier assignments |
| Optional local inference | Supported when configured | Supported when configured |
| Optional hosted advisory calls | Blocked by application policy | Only with applicable configuration and gates |
| Raw source to hosted adviser | Not part of adapter payload | Not part of adapter payload |

The assignment counts, modeled INR costs and sequential latency are illustrative plan outputs, not counts of actual executed inference tasks or measured savings. See [integration details](integrations.md) for the difference between local triage, hosted dispatch and the synthetic-only Codex route.

## Code map

| Module | Responsibility |
| :--- | :--- |
| [schema.ts](../src/lib/kavach/schema.ts) | Validated dossier and request schemas |
| [fixtures.ts](../src/lib/kavach/fixtures.ts) | Synthetic example dossiers |
| [vault.ts](../src/lib/kavach/vault.ts) | Sensitive-span masking and scoped encrypted mappings |
| [verifier.ts](../src/lib/kavach/verifier.ts) | Exact quotations, integer arithmetic and effective clause chains |
| [router.ts](../src/lib/kavach/router.ts) | Model assignment estimates and bounded optional local classification |
| [decision.ts](../src/lib/kavach/decision.ts) | Deterministic disposition, evidence projection and advisory integrations |
| [ollama.ts](../src/lib/kavach/ollama.ts) / [codex-frontier.ts](../src/lib/kavach/codex-frontier.ts) | Optional runtime adapters |
| [pipeline.ts](../src/lib/kavach/pipeline.ts) | Pipeline orchestration and audit record construction |
| [audit.ts](../src/lib/kavach/audit.ts) | Canonical JSON and SHA-256 fingerprints |
| [route.ts](../src/app/api/verify-dossier/route.ts) | Local API, matter expiry and sequential approval |
| [workbench.tsx](../src/app/workbench.tsx) | Interactive source, findings, policy and approval interface |

## Review and export

The deterministic assessment issues HOLD when a check is rejected or has an exception. READY_FOR_REVIEW is not an authorization to lend, award a tender or otherwise act. Advisory opinions are validated and bound back to known evidence IDs. They do not override the deterministic disposition.

Default demo identities exercise the server sequence. To use separately held local role keys, set both `KAVACH_ANALYST_KEY` and `KAVACH_MANAGER_KEY` to distinct values. A matter is bound to the browser session and expires in 30 minutes. The release records the review conclusion, including a hold where warranted. It doesn't authorize lending or award a tender.

JSON exports contain the canonical input hash, output hash, masking and routing trace, verification checks, approvals, timestamp and policy version. A server-generated SHA-256 fingerprint binds the record. The export is unsigned and may contain local source excerpts. Integrity verification recomputes SHA-256 over UTF-8 JSON with lexicographically sorted object keys. The standalone demo uses in-memory matters and browser-local workspace access. The air-gapped profile stores scoped matters in encrypted SQLite and supports named approvals and offline identity assertions. Site retention and network-level enforcement require deployment infrastructure.

For security assumptions and operational limitations, see [SECURITY.md](../SECURITY.md).
