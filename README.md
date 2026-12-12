# Kavach Pre-Router

**A local-first privacy gateway for AI requests and confidential documents.**

Use a local model offline or send approved English requests to a cloud model. Kavach protects the prompt and extracted document text locally, checks the answer, and restores placeholders for authorized users. Agents get masked answers. OpenRouter supports automated templates and [one-time review for free-form requests](docs/assistant.md#review-a-free-form-openrouter-request). Codex has a separate review workflow.

[Quickstart](#quickstart) · [Architecture](#architecture) · [Operator setup](docs/offline-privacy-operations.md) · [API reference](docs/gateway-api.md) · [Verification](#verification-and-release-status)

> [!IMPORTANT]
> This checkout is a release candidate. Live synthetic OpenRouter probes passed. Broader privacy qualification and target-site acceptance remain open. [Verification record](docs/superpowers/checkpoints.md)

## Try the assistant

On Linux x86-64 with Python 3.12, curl and Bash, install the locked environment and checksum-verified Qwen2.5 CPU model. The first setup needs package and model access. Setup also supports [offline installation, OpenRouter, the SDK and MCP](docs/assistant.md).

```sh
./setup-kavach.sh
./kavach-data/assist/kavach serve
```

In a second terminal, try a fictional contact.

```sh
./kavach-data/assist/kavach ask 'Repeat this contact exactly: avery.fixture@example.invalid'
```

The launcher issues separate 15-minute human and agent credentials. Renew local credentials with `./setup-kavach.sh --no-install`.

### V7 Privacy Core

For a new Codex installation with the optional compact English PII detector, run the following from the checkout.

```sh
./setup-kavach.sh --agent codex --with-compact-ner
./kavach-data/assist/kavach serve
```

The installer registers the `kavach_ask` MCP tool. **Only requests sent through Kavach are protected.** A host agent may still send its own chat, files and tool calls directly to a provider. Keep raw documents out of the agent's chat and use the local CLI for sensitive input. See [agent setup](docs/agent-setup.md) for Claude Code, Hermes and offline options.

For a trusted OpenAI-compatible program, run `./kavach-data/assist/kavach connect -- program` and select `kavach-private`. This sets the local endpoint and a submit-only credential for the child process. The command checks gateway availability and credentials before starting. [SDK example and limits](docs/connect.md)

| Installation option | Best starting point |
| --- | --- |
| No detector flag | Low latency for fixed templates with explicit private slots |
| `--with-compact-ner` | English BERT, identifier classifier and context-sensitive profile terms on CPU, about 29 MB of weights |
| `--with-gliner` | Higher coverage on free-form English documents with human review |
| `--with-ner` | Existing installations using the original 109 MB named-entity detector |

Choose one option. [Compare detection, excess masking and latency](docs/privacy-core-v5.md) before using confidential data.

[Privacy controls](docs/assistant.md#v4-privacy-controls) include expiring corrections across turns, optional typed placeholders and strict reply ordering. Kavach checks the serialized OpenRouter request before sending and signs the request and checked masked reply digests. [Verify a receipt](docs/assistant-disclosure-receipts.md) · [English detector](docs/local-ner.md) · [Rust experiment](docs/native-benchmark.md)

## Architecture

```mermaid
flowchart LR
    A[CLI · SDK · MCP] --> B[Local masking and policy]
    B -->|Local credential| C[Local model]
    B -->|Approved template| S[Check outgoing JSON]
    B -->|Submit for review| R[Inspect exact JSON]
    R -->|Approved once| S
    S -->|Pass| D[OpenRouter]
    S -->|Fail| E
    B -->|Uncertain| E[Hold locally]
    C --> F[Check reply locally]
    D --> F
    F --> G[Masked agent reply]
    F -->|Reveal permission| H[Restored user reply]
```

### Reviewed Codex and document workflows

<picture>
  <source media="(max-width: 600px)" srcset="docs/assets/kavach-data-flow-mobile.png">
  <img src="docs/assets/kavach-data-flow.png" width="100%" alt="Kavach masks prompts and extracted text locally or selects permitted task facts. A local summary needs no model. In connected mode a reviewer approves the exact JSON and destination, then Kavach sends it once to Codex and checks the reply locally. The original source, filename, and vault mappings stay local.">
</picture>

### How Codex approval works

1. **Submit.** Kavach masks one prompt or extracts and protects one document locally, then returns an opaque review ID.
2. **Approve.** A separate reviewer inspects the exact JSON, model, and destination, then approves that version and SHA-256 digest.
3. **Dispatch.** The original submitter uses that version and digest. Kavach consumes the approval, sends the approved JSON once, and checks the answer locally. A failed dispatch spends the approval.

The relay rejects altered prompts, repeat dispatches, and redirects. Only placeholders from the approved request can be restored. CLI progress and session metadata stay local. [Operator workflow](docs/offline-privacy-operations.md#send-a-masked-prompt-or-document-through-codex)

## Choose a workflow

| Need | Use | What can leave Kavach |
| --- | --- | --- |
| Ask about text or a document, or connect an agent | **Assistant** with a scoped credential | Masked local requests or approved templates, scoped conversation history and permitted tool data through OpenRouter. [Policy and limits](docs/assistant.md) |
| Send one free-form task through OpenRouter | **[Reviewed assistant](docs/assistant.md#review-a-free-form-openrouter-request)** | A separate reviewer approves the exact masked request. The original submitter can send it once. |
| Calculate a result without a model | **Local document summary** under high assurance | No provider request. Kavach extracts and verifies the result locally. |
| Use a model inside the site | **High-assurance gateway** with a configured loopback provider | Task-specific facts for one of six banking, legal, or personal tasks. Ambiguous inputs enter local review. |
| Use an existing OpenAI-compatible SDK | **Structural profile** with a configured loopback provider | Supported request shapes with recognized identifiers masked. Unknown sensitive text can remain. |
| Use cloud reasoning on masked text or permitted document facts | **Connected Codex review** with two named roles | The exact reviewed JSON body, sent once to the bound destination. |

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

For open-ended work, use `--submit-prompt prompt.txt --token-file kavach-data/cloud-submitter.token`. To summarize a document through the same masking path, use `--submit-document record.txt --mask-with-codex` with the submit credential. The operator must permit reviewed masked text in the site disclosure policy. [Masked prompt and document setup](docs/offline-privacy-operations.md#send-a-masked-prompt-or-document-through-codex)

<details>
<summary>Copy a setup prompt for your coding agent</summary>

```text
Set up the Kavach assistant locally from this checkout. Read docs/assistant.md.
Read docs/agent-setup.md and identify your host. On a new Linux x86-64
installation run ./setup-kavach.sh --with-compact-ner and append --agent codex,
--agent claude or --agent hermes for the matching host. For any other host,
leave out --agent and show the MCP entry. Preserve existing installation and
policy. Keep cloud dispatch off. Start ./kavach-data/assist/kavach serve on
loopback, then check the kavach_ask MCP tool with a fictional contact and
confirm that the reply stays masked. Use the agent credential only. Show me
the absolute MCP command, the human CLI command, and how to renew credentials.
Keep keys, tokens, vault contents and real documents out of chat and logs.
```

</details>

## Repository guide

| Component | Where to start |
| --- | --- |
| Python gateway and CLI | [Operator setup](docs/offline-privacy-operations.md) · [API reference](docs/gateway-api.md) · [Gateway source](kavach_prerouter/) |
| ClearVault review workbench | [Workbench quickstart](workbench/README.md#quick-start) · [Demo walkthrough](workbench/docs/demo-guide.md) |
| GLiNER2 training kit | [Colab notebook and audited training archive](training/colab-v2/) |
| Offline packaging and recovery | [Signed offline install](evaluation/qualification/offline-operator.md) · [Recovery commands](evaluation/qualification/RECOVERY.md) |

## Verification and release status

[V7 evaluation](docs/privacy-core-v7.md) · A fresh text CLI call took **65 ms** at the median, down from 708 ms with V6.3. This measures a running compact gateway and a synthetic loopback provider. Cloud inference adds separate latency.

On the final 1,000 English documents, V7 fully masked **93.10%** of scored spans, up from 91.87%. It restored 974/974 unchanged replies exactly for authorized users and held 26 documents. The separate changed-reply check passed 20 human cases and 20 agent cases.

**Keep sensitive requests under local review.** 10 of 173 annotated credentials were still partly or fully visible. The [outbound check](docs/assistant.md#handling-a-cloud-privacy-hold) caught only 4 of 230 incompletely masked documents. Inspect the proposed request before approval. Resubmit any pending free-form cloud reviews after upgrading.

For a quick development check, run `.venv/bin/python -m evaluation.check_v7 --smoke`. [Full parallel checks](docs/v7-checks.md) · [V6.3 results](docs/privacy-core-v6.3.md) · [Local model guide](docs/local-ner.md)

For the paired File #8,412 demo, build the workbench with Node.js 24 and run the bundled replay from the repository root. It verifies the ₹94.2 crore allowed bid, ₹17.8 crore excess, source citations, and ordered approvals. [Fixture and historical verification](evaluation/verification.md)

```sh
(cd workbench && npm ci && npm test && npm run typecheck && NEXT_TELEMETRY_DISABLED=1 npm run build)
.venv/bin/python -m evaluation.demo --workbench workbench
```

[CI workflow](.github/workflows/ci.yml) · [Qualification criteria](evaluation/qualification/scorecard.md) · [Readiness backlog](docs/readiness-95.md) · [Independent release goal](CLOUD_CODEX_GOAL.md) · [Dependency notices](docs/THIRD_PARTY_NOTICES.md) · [Provenance](REUSE.md)
