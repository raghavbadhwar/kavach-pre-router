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

Use a compatible Node.js environment (Node 22 recommended), npm and Git. The core demonstration needs no AI API key or model runtime. Internet access may be required to install dependencies; the default verification workflow then runs locally.

```bash
git clone https://github.com/raghavbadhwar/kavach.git
cd kavach
npm ci
npm test
npm run typecheck
NEXT_TELEMETRY_DISABLED=1 npm run build
NEXT_TELEMETRY_DISABLED=1 npm start -- --port 3915
```

Open **http://127.0.0.1:3915** in your browser. Keep the default **On-prem only** policy and select a bundled dossier. Inspect a finding, open its source citation, and complete analyst submission followed by manager sign-off to unlock export.

Development: `npm run dev -- --port 3915`.

> Keep this workbench on loopback. Do not deploy it to a public network or enter real client data without an independently reviewed deployment and security model. See [Security](SECURITY.md).

## Repository guide

```text
kavach/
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

The current workbench accepts structured JSON or plain text, not native PDF/OCR ingestion. It uses in-memory matters and local demo identities or separately configured role keys. Its exports are fingerprinted but not digitally signed. Production use would require, among other controls, enterprise identity, durable audit retention, host-level egress enforcement, validated extraction, deployment hardening and independent security assessment.

Potential next milestones: validated document ingestion; domain-specific legal review rules; stronger identity and audit controls; an independently evaluated privacy gateway. These are planned directions, not claims of implemented capabilities.

---

<p align="center"><strong>Private by design. Evidence before decisions.</strong></p>
<p align="center">Research prototype by Raghav Badhwar · <a href="docs/third-party-notices.md">Third-party notices</a></p>
