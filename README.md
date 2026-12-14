# Kavach Pre-Router

**Use a model for the language. Keep private facts under local control.**

Kavach is an English privacy gateway for the CLI, OpenAI-compatible clients and MCP agents. Run offline or connect an approved cloud provider. An authorized human can receive a restored answer. Agents receive masked answers.

[Install](#try-the-assistant) · [Private drafts](docs/private-drafts.md) · [Agent setup prompt](#connect-an-agent) · [How it works](#architecture) · [Test results](#verification-and-release-status)

> [!IMPORTANT]
> V8 is a release candidate. Automatic masking can miss private values in free-form text. Inspect every proposed free-form cloud request locally and keep unverified work offline. Only traffic routed through Kavach is covered.

## Try it without a model

Run this example from the checkout with Python 3.12. No server, package installation or API key is needed.

```sh
printf '%s\n' '{"recipient":"Avery Example","change":{"currency":"INR","before":"80000","after":"100000"}}' |
  python3.12 -m kavach_prerouter.drafts update
```

Kavach writes a draft for Avery with the exact change **INR +20,000.00 (+25.00%)**. The calculation, recipient and amounts stay on the machine. It sends no email.

| What you need | What the model can see |
| --- | --- |
| [Recurring emails from JSON or CSV](docs/private-drafts.md) | Nothing by default. Optionally request two public sentences once for up to 1,000 records. Verify the signed OpenRouter exchange before filling in private details locally. |
| [Recurring company forms](docs/assistant.md#protect-values-by-field-name) | Operator-defined field values and matching repeats are masked in supported records. Review unfamiliar formats locally. |
| [A CSV comparison](docs/assistant.md#choose-which-csv-columns-can-be-reviewed) | Only selected columns enter review. You can require every recipient or account value to be masked. |
| [Amounts, dates and appointment times](docs/offline-privacy-operations.md#verify-amounts-and-dates) | A task-specific document summary computes the result locally without a model. |
| [A local assistant](docs/assistant.md#run-locally) | Masked input sent to a loopback model. Network isolation remains a site responsibility. |
| [An approved cloud template](docs/assistant.md#authorize-automatic-cloud-requests) | Exact public instructions with opaque placeholders in declared slots. |
| [A free-form document or prompt](docs/assistant.md#review-a-free-form-openrouter-request) | The exact masked JSON that a separate reviewer approved for a single dispatch. |

## Try the assistant

On Linux x86-64 with Python 3.12, curl, flock and Bash, install the locked environment and checksum-verified Qwen2.5 CPU model. The first online setup needs package and model access. Setup also supports [offline installation, OpenRouter, the SDK and MCP](docs/assistant.md).

```sh
./setup-kavach.sh
./kavach-data/assist/kavach serve
```

In a second terminal, try a fictional contact.

```sh
./kavach-data/assist/kavach ask 'Repeat this contact exactly: avery.fixture@example.invalid'
```

The launcher issues separate 15-minute human and agent credentials. Renew local credentials with `./setup-kavach.sh --no-install`.

### Connect an agent

<details>
<summary>Copy a setup prompt for your coding agent</summary>

```text
Set up the Kavach assistant locally from this checkout. Read docs/assistant.md.
Read docs/agent-setup.md and identify your host. On a new Linux x86-64
installation with approved package and model access run the installer with
./setup-kavach.sh --with-compact-ner and append --agent codex,
--agent claude or --agent hermes for the matching host. For any other host,
leave out --agent and show the MCP entry. Preserve existing installation and
policy. Keep cloud dispatch off. For an isolated site use the staged assets
and wheelhouse procedure. Start ./kavach-data/assist/kavach serve on
loopback, then check the kavach_ask MCP tool with a fictional contact and
confirm that the reply stays masked. Use the agent credential only. Show me
the absolute MCP command, the human CLI command, and how to renew credentials.
Keep keys, tokens, vault contents and real documents out of chat and logs.
```

</details>

For a new Codex installation with the optional compact English PII detector, run the following from the checkout.

```sh
./setup-kavach.sh --agent codex --with-compact-ner
./kavach-data/assist/kavach serve
```

The Codex installer registers a local MCP server that offers the `kavach_ask` tool. A host agent may still send its own chat, files and tool calls directly to a provider. Keep raw documents out of the agent's chat and use the local CLI for sensitive input. See [agent setup](docs/agent-setup.md) for Claude Code, Hermes and offline options.

For a trusted OpenAI-compatible program, run `./kavach-data/assist/kavach connect -- program` and select `kavach-private`. This sets the local endpoint and a submit-only credential for the child process. The command checks gateway availability and credentials before starting. [SDK example and limits](docs/connect.md)

| Installation option | Best starting point |
| --- | --- |
| No detector flag | Low latency for fixed templates with explicit private slots |
| `--with-compact-ner` | English BERT, identifier classifier and context-sensitive profile terms on CPU, about 29 MB of weights |
| `--with-hybrid-ner` | Compact plus a selective second check with GLiNER on suspicious text |
| `--with-gliner` | GLiNER as the only neural detector, with human review |
| `--with-ner` | Existing installations using the original 109 MB named-entity detector |

Choose one option. [Compare masking, completion and latency](docs/privacy-core-v8.md) on the V8 sample before using confidential data.

For repeated requests, keep one client open. Each line is an independent prompt. Use [`pipe` for masked agent replies](docs/assistant.md#repeated-requests-from-a-script) and `ask --jsonl` for authorized human replies.

```sh
printf '%s\n' '{"prompt":"Confirm 24 parcels."}' '{"prompt":"List two schedule options."}' |
  ./kavach-data/assist/kavach pipe
```

[Privacy controls](docs/assistant.md#v4-privacy-controls) include expiring corrections, typed placeholders and strict reply ordering. For long chats, [reuse input offsets](docs/assistant.md#speed-up-repeated-history) only when local policy permits it. Kavach checks the serialized OpenRouter request before sending and signs the request and checked masked reply digests. [Verify a receipt](docs/assistant-disclosure-receipts.md) · [English detector](docs/local-ner.md) · [Rust experiment](docs/native-benchmark.md)

## Architecture

```mermaid
flowchart LR
    A[Prompt or file] --> B[Mask locally]
    B --> C{Policy}
    C -->|Allowed| D[Local model]
    C -->|Template or approval| E[Check cloud JSON]
    C -->|Uncertain| H[Hold locally]
    E -->|Pass| F[OpenRouter]
    E -->|Fail| H
    F --> G[Check reply locally]
    D --> G
    G -->|Reveal permission| I[Restore locally]
    G -->|Agent| J[Masked answer]
    G -->|Invalid reply| H
```

**When the answer comes back**, Kavach checks it against the issued placeholders. Unknown or damaged placeholders can stop delivery. The vault restores permitted values only for the authorized user. A masked agent gets no mapping. Correct placeholders alone cannot verify that the model attributed a fact to the right person.

[Private drafts](docs/private-drafts.md) take a shorter path. The model can supply public wording without receiving any record. The client inserts the private fields after checking the wording.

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
| Prepare recurring private correspondence | **[Local draft](docs/private-drafts.md)** | No inference by default. Optional model requests contain only a fixed public task. |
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

## Repository guide

| Component | Where to start |
| --- | --- |
| Python gateway and CLI | [Operator setup](docs/offline-privacy-operations.md) · [API reference](docs/gateway-api.md) · [Gateway source](kavach_prerouter/) |
| ClearVault review workbench | [Workbench quickstart](workbench/README.md#quick-start) · [Demo walkthrough](workbench/docs/demo-guide.md) |
| GLiNER2 training kit | [Colab notebook and audited training archive](training/colab-v2/) |
| Offline packaging and recovery | [Signed offline install](evaluation/qualification/offline-operator.md) · [Recovery commands](evaluation/qualification/RECOVERY.md) |

## Verification and release status

[V8 evaluation and reproduction](docs/privacy-core-v8.md) · [V7 results](docs/privacy-core-v7.md) · [Developer checks](docs/v7-checks.md)

**Use V8 for local evaluation. Keep free-form cloud requests under review.** On 2,000 new synthetic English documents, the hybrid detector hid every labeled value in 1,690 previews, up from 1,521 with V7.1. Another 260 previews had incomplete masking, including gaps in 6 of 398 credential labels. Kavach held 50 documents before preview. No prompts went to a live cloud provider in this test.

All 1,950 unchanged previews restored exactly for the authorized user. A separate test of rewritten answers passed 20 human cases and 20 masked agent cases. A model can still assign a value to the wrong person. Use the [verified workflow](docs/offline-privacy-operations.md#verify-amounts-and-dates) for supported calculations.

For repeated short prompts, a warm `ask --jsonl` client took **10.4 ms** at the median versus **77.6 ms** per fresh CLI invocation. Its first call took 569 ms. These measurements use a running compact gateway with a simulated loopback provider. Inference and internet latency are separate.

Inspect the [proposed request](docs/assistant.md#review-a-free-form-openrouter-request) before approval. Resubmit pending free-form cloud reviews after changing masking rules. To run the focused development check, use `.venv/bin/python -m evaluation.check_v7 --smoke`.

For the paired File #8,412 demo, build the workbench with Node.js 24 and run the bundled replay from the repository root. It verifies the ₹94.2 crore allowed bid, ₹17.8 crore excess, source citations, and ordered approvals. [Fixture and historical verification](evaluation/verification.md)

```sh
(cd workbench && npm ci && npm test && npm run typecheck && NEXT_TELEMETRY_DISABLED=1 npm run build)
.venv/bin/python -m evaluation.demo --workbench workbench
```

[CI workflow](.github/workflows/ci.yml) · [Qualification criteria](evaluation/qualification/scorecard.md) · [Readiness backlog](docs/readiness-95.md) · [Independent release goal](CLOUD_CODEX_GOAL.md) · [Dependency notices](docs/THIRD_PARTY_NOTICES.md) · [Provenance](REUSE.md)
