# Demo walkthrough

[Back to ClearVault](../README.md)

**Audience:** reviewers, innovation teams and engineers. **Use synthetic data only.** The demo does not require an external AI service.

## 1. Start locally

Follow the [quick start](../README.md#quick-start) and open http://127.0.0.1:3915. Leave the default **On-prem only** policy enabled. The workbench begins with the synthetic underwriting dossier.

## 2. Underwriting: follow the evidence

Inspect the borrower dossier, privacy vault, route plan and verification findings. Open a source citation and trace it to the corresponding page and line.

| Check | Source-derived result |
| :--- | :--- |
| Debt-service coverage | 1.80×, computed from the supplied cash flow and debt service |
| Effective facility cap | ₹4.5 crore from the linked 2026 amendment, superseding the ₹7 crore cap |
| Requested facility | ₹5 crore; ₹50 lakh over the effective cap |
| Unsupported claim | Rejected because the quoted assertion does not match the cited source line |

The review disposition is HOLD. A correct arithmetic check does not cancel a separate exception.

## 3. Tender: reproduce an arithmetic exception

Select the synthetic infrastructure tender. Inspect the bill of quantities and the explicitly linked rate circular. The effective contingency is 5%, not the earlier 8%.

The deterministic total is ₹1,05,00,000 including contingency, compared with the draft claim of ₹1,17,60,000. The draft is 12% above the verified total. Review the supporting lines and the hold disposition.

## 4. Compare routing policies

The model routing comparison uses illustrative estimates, not measured provider pricing or latency. The raw comparison is limited to the built-in synthetic fixtures; it does not transmit raw data. With no optional integrations configured, the deterministic result remains available.

If testing model integrations, read [configuration](integrations.md) first. Keep real data out of this demonstration.

## 5. Complete human review

Use the analyst submission and then manager sign-off in the interface. With no role keys configured, demo identities are used. After sign-off, download the JSON review record or use print/PDF.

The record includes hashes, evidence and routing trace, timestamps and approvals. It is an unsigned, fingerprinted review record, not a legal opinion, signed attestation, lending approval or tender award. Handle exported source excerpts as sensitive.

## What to look for

- Can each supported claim be traced to evidence rather than accepted on model authority?
- Are exceptions retained even when AI advice is unavailable?
- Is the routing plan clearly distinguished from actual model execution?
- Does the human approval sequence gate the final export?

For input syntax see [Dossier format](dossier-format.md); for automated checks see [Verification](verification.md).
