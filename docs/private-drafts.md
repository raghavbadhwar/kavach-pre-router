# Draft once and fill in private details locally

Use this workflow for repeated updates, reminders and confirmations. Kavach can ask an approved model for an opening and closing sentence. It keeps the recipient, labels, values, amounts and arithmetic on the client. It renders drafts for human review. Nothing sends email.

A cloud model can improve the wording. It cannot reason about a private record that it never sees. For questions about the contents of a document, use [local inference or a reviewed disclosure](assistant.md#review-a-free-form-openrouter-request).

## Try a private update

Run this in the checkout with Python 3.12. It works without installed packages, a server, a model or a provider account.

```sh
printf '%s\n' '{"recipient":"Avery Example","facts":{"Office":"West"},"change":{"currency":"INR","before":"80000","after":"100000"}}' |
  python3.12 -m kavach_prerouter.drafts update
```

```text
Dear Avery Example,

Here is your update.

Office: West
Previous amount: INR 80,000.00
New amount: INR 100,000.00
Change: INR +20,000.00 (+25.00%)

Please let me know if you have any questions.
```

Use a private file or pipe from a trusted local program for real data. Avoid putting private values in shell history, agent chats or build logs. Treat the rendered output as confidential.

## Reuse wording with a spreadsheet

After [setup](../README.md#try-the-assistant), the launcher accepts the same commands. The following fictional batch uses built-in wording.

```sh
umask 077
K=./kavach-data/assist/kavach
"$K" draft update --csv <<'CSV'
recipient,Office,currency,before,after
Avery Example,West,INR,80000,100000
"Sample, Jules",East,USD,240.50,216.45
CSV
```

- Use a single JSON object for one plain-text draft. A JSON array or CSV returns a JSON array of drafts in input order. JSON objects require a `recipient` and at least one fact or a `change`. Each `facts` value is a string.
- For CSV use the exact `recipient` header. The optional calculation requires all three headers `currency`, `before` and `after`. Other columns become named facts. Use unique headers and quote commas. Empty cells, multiline fields and irregular rows fail validation.
- Use INR, USD, EUR or GBP and nonnegative decimal strings with at most 15 whole digits and two decimal places. The previous amount must be positive. Kavach uses decimal arithmetic, rounds percentages half up and describes tiny nonzero changes as under 0.01%.
- The limit is 1,000 records, 2,000,000 input bytes and 32 facts per record. Use printable, single-line values without surrounding whitespace. A malformed record stops the entire batch before any wording request or output.
- Use `update`, `reminder` or `confirmation`. The command defaults to local wording. Even with a cloud credential it needs `--generate` or `--use-assistant` to request wording.

## Use a local model once

With the local assistant running, inspect the instruction and generate a reusable file. Keep its opening sentence, literal `[details]` line and closing sentence. Read both sentences for tone and meaning before reusing them. Checks on format cannot establish factual accuracy.

```sh
umask 077
K=./kavach-data/assist/kavach
"$K" draft reminder --prompt
"$K" draft reminder --generate > reminder.txt
```

After reviewing the file, the next command works even when the gateway is stopped.

```sh
"$K" draft reminder --template reminder.txt --csv < records.csv > drafts.json
```

Use `--use-assistant` in place of `--template reminder.txt` to request wording once per valid batch. The same two sentences surround each locally rendered record. The structural check rejects extra lines, numbers, links and unknown markers. A refused response produces no private drafts.

## Use OpenRouter with a signed record

This is an opt-in **connected** installation. Keep it separate from an air-gapped site. Choose an approved provider and model that support the configured zero-retention and no-fallback options. The names below are fictional. Supply the provider key through an owner-only file on the gateway.

```sh
export KAVACH_OPENROUTER_PROVIDER=example
export KAVACH_OPENROUTER_MODEL=example/fixture
D="$PWD/kavach-data/wording"
./setup-kavach.sh --cloud --drafts-only --data-dir "$D"
export KAVACH_OPENROUTER_KEY_FILE=/private/openrouter.key
"$D/kavach" serve
```

Setup uses the three exact instructions printed by `kavach draft --templates`. There are no private slots, tools or free-form approval route in this policy. Kavach will refuse to replace a different policy. Renew short-lived credentials with the same flags and `--no-install`. An existing operator can review the exported templates and add selected literals to a separately managed policy.

On the trusted client, set the same provider and model names. The client needs no provider API key. Retrieve the gateway's **public** signing key and confirm it independently with the operator before pinning it. Use a fresh private directory for outputs. Never replace a known pin automatically.

```sh
umask 077
K=./kavach-data/wording/kavach
"$K" receipt-key
```

Save the confirmed base64 public key in `gateway.pub`. With that pin, generate wording without supplying any records.

```sh
export KAVACH_OPENROUTER_PROVIDER=example
export KAVACH_OPENROUTER_MODEL=example/fixture
"$K" draft update --generate --verify-with gateway.pub > update.txt 2> receipt.json
```

Check the exit status. On success standard error contains the signed receipt and standard output contains only the reusable wording. On failure standard error is diagnostic and a dispatch may already have occurred. Do not retry automatically. Inspect the wording, then fill in the records entirely offline.

```sh
"$K" draft update --template update.txt --csv < records.csv > drafts.json
```

The client reconstructs the expected public provider body independently and verifies its exact digest, the checked masked answer bytes, the route, the named destination and the gateway's [Ed25519 signature](assistant-disclosure-receipts.md). A different prompt, extra history, changed answer, changed provider options or wrong signing key prevents rendering. This check is also available with `--use-assistant`. It only applies to this OpenRouter workflow.

A receipt authenticates the gateway's account of the exchange. It contains no timestamp or nonce, so it cannot establish freshness. It cannot prove provider deletion, absence of other network traffic, or the truth of the generated prose. Protect the receipt, which still contains digests and routing metadata.
