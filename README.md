# Kavach Pre-Router

**A local-first privacy gateway for AI requests and confidential documents.**

Run supported workflows inside an air-gapped environment. On a connected Linux host, send a task's approved facts to an OpenAI model through the installed Codex CLI. Kavach keeps the original document, filename, and vault mappings local.

[Quickstart](#quickstart) · [Architecture](#architecture) · [Operator setup](docs/offline-privacy-operations.md) · [API reference](docs/gateway-api.md) · [Verification](#verification-and-release-status)

> [!IMPORTANT]
> This checkout is a release candidate. Local and synthetic Codex replays have passed. Live GPT‑6.1 Terra acceptance, broader English privacy qualification, and intended-site acceptance remain open. [Verification record](docs/superpowers/checkpoints.md#hybrid-document-release-through-codex)

## Choose a workflow

| Need | Use | What can leave Kavach |
| --- | --- | --- |
| Calculate a result without a model | **Local document summary** under high assurance | No provider request. Kavach extracts and verifies the result locally. |
| Use a model inside the site | **High-assurance gateway** with a configured loopback provider | Task-specific facts for one of six banking, legal, or personal tasks. Ambiguous inputs enter local review. |
| Use an existing OpenAI-compatible SDK | **Structural profile** with a configured loopback provider | Supported request shapes with recognized identifiers masked. Unknown sensitive text can remain. |
| Use cloud reasoning on approved document facts | **Connected Codex review** with two named roles | The exact reviewed JSON body, sent once to the bound destination. |

[Task contracts](evaluation/qualification/holdout_contract.md) · [Supported endpoints and file types](docs/gateway-api.md#api-compatibility)

## Quickstart

Clone the private repository with your GitHub credentials, then run these commands from its root. The dependency install needs a staged wheelhouse or package access. The demo itself uses fictional data and loopback providers with no live model account.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r requirements.lock
.venv/bin/python -m evaluation.demo
```

The demo prints the exact request seen by the synthetic provider and checks that the authorized caller gets the original values back. [Example capture](evaluation/first-roundtrip.json) · [Signed offline installation](evaluation/qualification/offline-operator.md)

### Summarize your first local document

After initializing the high-assurance gateway and issuing a task-scoped submit credential, try a fictional payment summary.

```sh
printf '%s\n' 'Proposed payment: INR 1200.' > kavach-data/example-payment.txt
.venv/bin/python -m kavach_prerouter --submit-document kavach-data/example-payment.txt \
  --token-file kavach-data/analyst.token
```

Use `--review-with-codex` to prepare a connected review after configuring the native Codex executable and its file-backed login. Preparing the review makes no hosted request. A separate reviewer must inspect and approve the payload, and the original submitter must dispatch it. [Start the gateway and issue a token](docs/offline-privacy-operations.md#run-the-gateway-against-your-local-provider) · [Configure and review a Codex release](docs/offline-privacy-operations.md#review-a-document-with-codex)

<details>
<summary>Copy a setup prompt for your coding agent</summary>

```text
Set up Kavach Pre-Router from this checkout. Read README.md and
docs/offline-privacy-operations.md. Create a Python 3.12 virtual environment,
install the hash-locked requirements, and run the fictional loopback demo.
Report the observed result and tell me how to start the local gateway.
Keep cloud dispatch disabled. Use fictional data and keep credentials out
of the repository, command output, and chat.
```

</details>

## Architecture

```mermaid
flowchart TD
    accTitle: Kavach local and connected data paths
    subgraph SITE["Inside your environment"]
        INPUT["Document or API request"] --> POLICY["Authenticate scope and apply policy"]
        POLICY -->|High assurance| FACTS["Extract task-specific facts"]
        POLICY -->|Structural| MASK["Mask identifiers with the scoped vault"]
        FACTS -->|No model| VERIFY["Calculate or verify locally"]
        FACTS -->|Local model| LOOP["Loopback provider"]
        FACTS -->|Connected Codex| REVIEW["Named approval and one-use dispatch"]
        MASK --> LOOP
    end
    subgraph CLOUD["Optional cloud inference"]
        MODEL["OpenAI Codex model"]
    end
    REVIEW -->|Approved JSON only| MODEL
    MODEL -->|Model response| VERIFY
```

### How connected approval works

```mermaid
sequenceDiagram
    accTitle: One-use Codex approval and dispatch
    actor Submitter
    participant Kavach
    actor Reviewer
    participant Cloud as OpenAI Codex model
    Submitter->>Kavach: Submit one document for Codex review
    Kavach-->>Submitter: Opaque review ID
    Reviewer->>Kavach: Prepare and inspect the bound request
    Kavach-->>Reviewer: Exact JSON, model, destination, version, SHA-256
    Reviewer->>Kavach: Approve that version and digest
    Submitter->>Kavach: Dispatch the approved version and digest
    Kavach->>Kavach: Consume approval and validate the Codex call
    Kavach->>Cloud: Send the exact approved JSON
    Cloud-->>Kavach: Model result
    Kavach-->>Submitter: Independently checked result
```

The relay rejects changed prompts, repeat dispatches, and upstream redirects. Kavach omits CLI progress and session metadata from the released body and returns only the locally verified result. A failed dispatch spends the approval. [Privacy and file lifecycle controls](docs/offline-privacy-operations.md)

## Repository guide

| Component | Where to start |
| --- | --- |
| Python gateway and CLI | [Operator setup](docs/offline-privacy-operations.md) · [API reference](docs/gateway-api.md) · [Gateway source](kavach_prerouter/) |
| ClearVault review workbench | [Workbench quickstart](workbench/README.md#quick-start) · [Demo walkthrough](workbench/docs/demo-guide.md) |
| GLiNER2 training kit | [Colab notebook and audited training archive](training/colab-v2/) |
| Offline packaging and recovery | [Signed offline install](evaluation/qualification/offline-operator.md) · [Recovery commands](evaluation/qualification/RECOVERY.md) |

## Verification and release status

At runtime commit `c509660`, **959 Python tests** and **38 workbench tests** passed. The native Codex replay captured the exact approved JSON using synthetic fixtures. On a short fictional document, local summaries took **4.14 ms p95**, and opening a cloud review took **8.49 ms p95**. Those timings exclude human approval and cloud inference. [Measured results and replay commands](docs/superpowers/checkpoints.md#hybrid-document-release-through-codex)

For the paired File #8,412 demo, build the workbench with Node.js 24 and run the bundled replay from the repository root. It verifies the ₹94.2 crore allowed bid, ₹17.8 crore excess, source citations, and ordered approvals. [Fixture and historical verification](evaluation/verification.md)

```sh
(cd workbench && npm ci && npm test && npm run typecheck && NEXT_TELEMETRY_DISABLED=1 npm run build)
.venv/bin/python -m evaluation.demo --workbench workbench
```

[CI workflow](.github/workflows/ci.yml) · [Qualification criteria](evaluation/qualification/scorecard.md) · [Readiness backlog](docs/readiness-95.md) · [Independent release goal](CLOUD_CODEX_GOAL.md) · [Dependency notices](docs/THIRD_PARTY_NOTICES.md) · [Provenance](REUSE.md)
