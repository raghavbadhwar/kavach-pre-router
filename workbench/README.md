<p align="center">
  <img src="docs/assets/kavach-banner.svg" alt="ClearVault — private by design, evidence before decisions" width="100%">
</p>

<h1 align="center">ClearVault</h1>
<p align="center"><strong>Privacy-first AI for confidential document review.</strong></p>
<p align="center">Local-first prototype · Evidence-linked verification · Human approval</p>
<p align="center"><sub>Formerly Kavach · Existing repository and runtime identifiers are retained for compatibility.</sub></p>
<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#how-it-works">Architecture</a> ·
  <a href="docs/demo-guide.md">Demo walkthrough</a> ·
  <a href="docs/integrations.md">Model integrations</a> ·
  <a href="SECURITY.md">Security</a>
</p>

---

## The problem

Regulated organisations need AI to make sense of complex documents, but confidentiality, inaccurate calculations, unsupported claims and outdated clauses can make unreviewed AI outputs unsuitable for consequential decisions.

ClearVault is a working local-first prototype that separates deterministic document verification from optional AI advice. It is designed to make each supported finding traceable to source evidence, restrict what optional hosted models can receive, and require human approval before releasing a review record.

> **Project status:** local research and demonstration MVP. The current examples cover Indian NBFC underwriting and infrastructure tender review using synthetic dossiers. Legal and other regulated workflows are potential extensions, not validated product capabilities. Not a production compliance certification.

## What ClearVault does

| Capability | What the prototype implements |
| :--- | :--- |
| **Privacy vault** | Pattern matching, local English entity recognition and user-defined sensitive terms; scoped AES-256-GCM encrypted placeholder mappings. |
| **Evidence verification** | Exact page-and-line quotation checks, deterministic arithmetic and explicit clause-supersession rules. |
| **Policy-aware routing** | On-premises-only default; optional bounded local inference or explicitly configured hosted advisory integrations. |
| **Human oversight** | Deterministic hold decisions, separately displayed advisory opinions, analyst submission and manager sign-off. |
| **Review record** | JSON and print/PDF export after sign-off; SHA-256 fingerprint over the audit record. |

## See it in action

The included synthetic dossiers demonstrate why a plausible answer is not necessarily a verified one.

| Scenario | Example finding | Result |
| :--- | :--- | :--- |
| SME underwriting | Earlier facility cap: ₹7 crore; linked amendment: ₹4.5 crore; requested facility: ₹5 crore. | **Hold** — request exceeds the effective cap by ₹50 lakh. |
| Infrastructure tender | Draft total: ₹1,17,60,000; recomputed total with effective contingency: ₹1,05,00,000. | **Exception** — the draft is 12% above the verified amount. |
| Evidence integrity | A draft assertion cites a source line that does not contain the quoted text. | **Rejected** — no exact source match. |

[Follow the five-minute demo walkthrough →](docs/demo-guide.md)

## How it works

```mermaid
flowchart LR
    A["Local dossier intake"] --> B["Privacy vault"]
    A --> C["Deterministic verifier"]
    B --> D["Optional local triage"]
    C --> E["Evidence-bound disposition"]
    E --> F["Optional AI adviser"]
    E --> G["Analyst review"]
    F -. "Advice only" .-> G
    G --> H["Manager sign-off"]
    H --> I["Review record"]
```

The adviser cannot replace a deterministic hold or release a review record. When hosted advice is explicitly enabled, its input is a closed projection of evidence IDs, statuses, unit categories and counts, rather than raw documents, source quotations, original identifiers or exact financial amounts. Model availability is not required for deterministic verification.

[Explore the architecture and data boundaries →](docs/architecture.md)

## Quick start

Use Node.js 24, npm and Git. The core demonstration needs no AI API key or model runtime. Internet access may be required to install dependencies; the default verification workflow then runs locally.

```bash
git clone https://github.com/raghavbadhwar/kavach-pre-router.git
cd kavach-pre-router/workbench
npm ci
npm test
npm run typecheck
NEXT_TELEMETRY_DISABLED=1 npm run build
NEXT_TELEMETRY_DISABLED=1 npm start -- --port 3915
```

Open **http://127.0.0.1:3915** in your browser. Keep the default **On-prem only** policy and select a bundled dossier. Inspect a finding, open its source citation, and complete analyst submission followed by manager sign-off to unlock export.

Development: `npm run dev -- --port 3915`.

> Keep this workbench on loopback. Do not deploy it to a public network or enter real client data without an independently reviewed deployment and security model. See [Security](SECURITY.md).

## Local pre-router and File #8,412

Start the independent gateway and its local echo provider using the [Kavach Pre-Router instructions](../README.md). Point the workbench at its loopback base URL and the same mode-`0600` file containing the gateway's 32-byte signing key in hex.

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

## Repository guide

```text
workbench/
├── src/
│   ├── app/                     Next.js workbench and local API
│   └── lib/kavach/              Verification, privacy and advisory logic
├── __tests__/                   Vitest suites
├── docs/
│   ├── architecture.md          System design and data boundaries
│   ├── demo-guide.md            Guided synthetic demonstration
│   ├── integrations.md          Local and hosted model configuration
│   ├── dossier-format.md        Input schema and supported rules
│   ├── verification.md          Test map and validation procedure
│   ├── third-party-notices.md   Interface provenance
│   └── assets/                  Repository graphics
├── licenses/                    Third-party license notices
├── SECURITY.md                  Threat boundary and known limitations
└── README.md
```

Built with TypeScript, Next.js, React, Zod and Vitest. The deterministic verification engine uses integer arithmetic rather than generated calculations.

## Documentation

| Read | For |
| :--- | :--- |
| [Demo walkthrough](docs/demo-guide.md) | Reviewers evaluating the prototype |
| [Architecture](docs/architecture.md) | Engineers and technical decision-makers |
| [Model integrations](docs/integrations.md) | Operators configuring local or optional hosted inference |
| [Dossier format](docs/dossier-format.md) | Developers preparing structured test inputs |
| [Verification](docs/verification.md) | Contributors validating behaviour |
| [Security and limitations](SECURITY.md) | Security, privacy and risk reviewers |
| [Third-party notices](docs/third-party-notices.md) | Dependency and design attribution |

## Current scope and next steps

The current workbench accepts structured JSON or plain text, not native PDF/OCR ingestion. The standalone profile uses in-memory matters. The air-gapped profile stores scoped matters in an encrypted SQLite-backed store and supports a named operator roster and offline identity assertions. Its exports are fingerprinted but not digitally signed. Production use would require, among other controls, enterprise identity, durable audit retention, host-level egress enforcement, validated extraction, deployment hardening and independent security assessment.

Potential next milestones: validated document ingestion; domain-specific legal review rules; retention validation and independent evaluation on deployment hardware. These are planned directions, not claims of implemented capabilities.

## Interface provenance

Vercel's [Geist design system](https://vercel.com/geist/introduction) informs the interface. The comparison and verifier filters use native radio groups styled in the workbench. Locally served DM Sans font files come from [Astryx Matcha 0.7.17](https://www.npmjs.com/package/@astryxdesign/theme-matcha/v/0.7.17), with Geist Serif for display and Geist Mono for evidence and numerical comparisons. The model trace and task assignment disclosures adapt [Vercel's AI Elements Task](https://github.com/vercel/ai-elements/blob/ca8be600bfd01b3131f9bf6134b51602a71f4374/packages/elements/src/task.tsx) with a native keyboard-operable trigger. The button adapts [shadcn/ui's registry component](https://github.com/shadcn-ui/ui/blob/055aa6b7837b1808456a24beb4c97a677864aa82/apps/v4/registry/new-york-v4/ui/button.tsx) and imports the narrow Radix Slot package. The document icon is the MIT-licensed [Next.js starter asset](https://github.com/vercel/next.js/blob/v15.5.29/packages/create-next-app/templates/default-tw/js/public/file.svg) and is served locally. License notices are in `licenses/`.

---

<p align="center"><strong>Private by design. Evidence before decisions.</strong></p>
<p align="center">Research prototype by Raghav Badhwar · <a href="docs/third-party-notices.md">Third-party notices</a></p>
