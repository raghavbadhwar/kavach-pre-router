# Officer receipt for fictional tender File #8,412

**HOLD — the ₹112 crore bid exceeds the effective limit by ₹17.8 crore.** The file’s assessment date is 23 November 2026. The 2026 circular permits 94.2% of the approved estimate from 1 August through 31 December 2026. The earlier 95% circular expired on 31 July. [Source dossier](https://github.com/raghavbadhwar/kavach/blob/c188d5b3eb3ac58703379090db95da0cfd6768ed/src/lib/kavach/fixtures.ts#L46-L71)

| Evidence | Inspectable source | Recorded value |
| --- | --- | --- |
| Approved estimate | `estimate`, page 1, line 2 | `TENDER_BASE=1000000000` rupees |
| Bid submitted | `bid`, page 1, line 2 | `TENDER_BID=1120000000` rupees |
| Effective limit | `rate-2026`, page 1, line 1 | `CLAUSE TENDER_LIMIT 2026-08-01=9420 SUPERSEDES rate-2025 VALID_THROUGH 2026-12-31` |

**Allowed amount.** ₹1,000,000,000 × 9,420 ÷ 10,000 = ₹942,000,000, or **₹94.2 crore**.

**Excess.** ₹1,120,000,000 − ₹942,000,000 = ₹178,000,000, or **₹17.8 crore**. The workbench performs the calculation in whole rupees. It preserves the result during a local provider outage. [Verifier](https://github.com/raghavbadhwar/kavach/blob/c188d5b3eb3ac58703379090db95da0cfd6768ed/src/lib/kavach/verifier.ts)

The workbench recorded the analyst’s review followed by the manager’s review and issued a certificate for that sequence. The premature manager action returned HTTP 409. Both on-premises runs, including the induced provider outage, recorded zero calls to the simulated external destination. The original checked-in replay includes the certificate digest, cited lines, exact protected provider request, authorized restored response and separately approved synthetic adviser projection. [Replay](paired-replay.json) · [Verification commands](verification.md)

To inspect a newly generated receipt, run this command with the path returned by the fresh-checkout demo. The certificate digest identifies that individual approval run.

```sh
jq '.workbench | {file, disposition, rate_basis_points, allowed_rupees, excess_rupees, evidence, approvals, certificate_sha256, on_prem_external_calls, on_prem_outage_external_calls}' ../fictional-tender.json
jq '.gateway | {exact_provider_request_utf8, restored_exactly: (.input == .restored), protected_identifiers_seen_upstream, neutral_reference_preserved}' ../fictional-tender.json
```

[Run the tender from a fresh checkout](qualification/RELEASE_V4.md#fresh-checkout-and-first-request)
