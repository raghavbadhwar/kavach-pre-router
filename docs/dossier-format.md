# Dossier format

[Back to ClearVault](../README.md)

The workbench accepts plain text or structured JSON. It does not currently extract directly from PDFs, scanned files or images. Use synthetic inputs for development.

## Input and rule syntax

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

## Validation constraints

The [Zod schema](../src/lib/kavach/schema.ts) accepts up to 25 documents, 60 pages per document, 120 lines per page, 500 characters per line, 50 declared entities and 100 claims. Document and claim IDs must be unique within their respective arrays. Page and line references start at 1. The request schema caps the custom text at 200,000 characters; the API separately rejects request bodies over 300 KB.

Plain text is split into documents and pages locally; structured JSON lets you provide explicit claims, declared entities and the review as-of date. For an unknown claim type, an exact quotation match establishes verbatim grounding only, not the truth of the underlying statement or its legal meaning.

See the [synthetic examples](../src/lib/kavach/fixtures.ts) and [verifier implementation](../src/lib/kavach/verifier.ts) for the complete supported rules and rejection conditions.
