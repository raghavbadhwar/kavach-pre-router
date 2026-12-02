# Verification and development

[Back to ClearVault](../README.md)

## Run checks locally

```bash
npm ci
npm test
npm run typecheck
NEXT_TELEMETRY_DISABLED=1 npm run build
```

These are the project's existing test, typecheck and build scripts. No claim of a new passing test run is made by this documentation.

## Existing test suites

| Suite | Area |
| :--- | :--- |
| [verifier.test.ts](../__tests__/verifier.test.ts) | Tender arithmetic, exact source matching, effective clause chains |
| [vault.test.ts](../__tests__/vault.test.ts) | Sensitive token masking and scope |
| [router.test.ts](../__tests__/router.test.ts) | Model policy routing |
| [decision.test.ts](../__tests__/decision.test.ts) | Deterministic disposition and model opinion binding |
| [decider.test.ts](../__tests__/decider.test.ts) | Typed decision adapter behaviour |
| [codex-frontier.test.ts](../__tests__/codex-frontier.test.ts) | Frontier demo conditions |
| [audit.test.ts](../__tests__/audit.test.ts) | Audit fingerprinting |

## Manual review

Use the [demo guide](demo-guide.md) to exercise the UI. Confirm that on-premises-only mode produces no hosted advisory attempts; test optional integrations separately with synthetic data, inspect the evidence-linked disposition, and verify that manager sign-off is gated by analyst submission.

## Contribution principles

- Prefer deterministic checks for supported arithmetic and rule evaluation.
- Add tests for boundary conditions, negative cases and malformed evidence.
- Keep optional model advice separate from deterministic policy and human release.
- Use synthetic fixtures; do not commit personal data, client files, credentials, exported audit records or build artifacts.
- Update the documentation when a policy boundary or supported capability changes.

Application tests are not a substitute for penetration testing, network egress verification or a deployment-specific threat assessment.
