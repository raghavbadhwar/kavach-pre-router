# Release checkpoints

Use [the release goal](../../CLOUD_CODEX_GOAL.md) to resolve scope. The gateway and workbench use separate feature branches. Start against the current remote base of each repository and record the exact two SHAs when checking them together.

| Checkpoint | Evidence to record |
| --- | --- |
| Baselines | Pinned MaskFlow smoke results, existing workbench `npm ci`, `npm test`, `npm run typecheck` and `NEXT_TELEMETRY_DISABLED=1 npm run build`. Record the optional `python3 evaluation/check_reference.py` result separately. |
| First round trip | An ordinary OpenAI client sends synthetic text to loopback Chat Completions. A separate provider captures the serialized request with zero seeded protected values. The authenticated caller receives the exact text on echo. |
| Persistence and routing | A real service replacement retains the test key and storage. Check expiry, concurrent requests and two tenants with the same conversation label. Count calls to independent local and simulated external listeners for success, outage, unknown policy and an allowed synthetic projection. |
| Compatibility | Exercise each advertised endpoint and format over HTTP. Check split streamed placeholders, valid tool JSON, embeddings vectors, model listing, and scoped upload, reference and retrieval. Unsupported shapes must fail before a provider call. |
| Workbench | Use its normal HTTP entry point to replay fictional tender File #8,412, recover ₹94.2 crore allowed and ₹17.8 crore excess, and exercise existing approvals. Check superseded or ambiguous rules, missing evidence, smallest supported discrepancy and provider outage. |
| Release | Reproduce pinned install, test suite, and synthetic demo in clean checkouts. Review the integrated commits, then open linked draft PRs where access permits. Record actual results and explicitly label any environmental or unverified case. |

For each completed checkpoint, record the commit SHA, UTC date, exact commands and results, the tests and formats covered, and the next runnable command. Keep any provider capture limited to synthetic fixtures. The gateway CI runs the standalone commands. For the final two-repository check, run `python -m evaluation.demo --workbench /path/to/kavach` against the checked-out workbench commit.

Assign the shared service wiring and dispatch policy to an integrator. After interfaces are established, keep persistence, protocol, file formats and workbench edits in their own worktrees. Review each change against the interface it consumes before integrating it. The release owner merges and deploys.

## Offline privacy lab, 1 December 2026

Gateway release base `7cefd26`, candidate gateway source `30f854d`. The offline wheel install, regression suite, isolated provider captures and fresh-matter benchmark are recorded in [the lab runbook](../../evaluation/LOCAL_LAB.md). Rerun the main evidence gate with `evaluation/disconnected.sh -m evaluation.privacy_replay --output my-capture.json` in the prepared archive. The scored baseline deliberately fails one structural occurrence. Full contextual coverage remains unachieved.

## Offline assurance qualification

The development base is `20cda8f`. Reproduce its fixture baseline with `python -m pytest -q` and `evaluation/disconnected.sh -m evaluation.privacy_replay` in the documented offline environment. The evaluation team froze the 100-point rubric in `d64bab0`; its SHA-256 is `08a660f1140c9942ba3e4fbce9c8a1c8c2231c0a96df439d601324c72ba1cd57`. The independent 300-document holdout plaintext SHA-256 is `8c7d5d6bbcce3f59f55d1860cb7e23a7e85928359c381ca6065a72ecfd544ea9`. Implementers work from six public task specifications and the separate development set.

The first qualification commit chain adds bounded observability and a local review client. Reproduce the pre-integration checks with `python -m pytest -q tests/test_observability.py` and `python -m evaluation.qualification.routing`. These checks use synthetic loopback providers. The complete candidate must also pass the model, holdout, recovery and timed load gates described by the frozen scorecard.
