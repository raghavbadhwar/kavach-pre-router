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

### Frozen qualification candidate

The first blind candidate is `6b69ea22f2b3c3fb9f5f9a7161d7abcc8515f50b`. The selected model is Qwen2.5-0.5B-Instruct Q4_K_M with SHA-256 `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`. The 1.5B comparison and distinct standalone-model and gateway-verified results are in the development report. A production source change requires a new candidate identifier.

To resume an interrupted local regression gate in the shared environment:

```sh
cd /workspace/kavach-qualification-v1
KAVACH_LAB_PYTHON=/workspace/kavach-release/.venv/bin/python evaluation/disconnected.sh -m pytest -q
```

For an interrupted soak, start a fresh continuous 1,800-second measurement and keep the partial artifact separate:

```sh
cd /workspace/kavach-qualification-v1
out=$(mktemp -d /workspace/scratch/kavach-resumed-soak.XXXXXXXX)
KAVACH_LAB_PYTHON=/workspace/kavach-release/.venv/bin/python evaluation/disconnected.sh \
  -m evaluation.qualification.load --profile high-assurance --seconds 1800 --output "$out/results"
```

For an authorized independent holdout rerun, use the sealed scorer's instructions and the checksum in its commitment. The owner must verify the source and corpus hashes before dispatch. Keep hand-labeled answers out of the gateway and its model input.

### Second qualification candidate in development

The first candidate held all 600 blind operations. Its 450 eligible operations therefore had zero automatic completions. A public control through the same authenticated gateway reached its separate provider. The evaluator committed a new independent 300-document holdout before releasing the first one for diagnosis. The second plaintext SHA-256 is `dc15c758db58faf40308f3e1444ffd5c820d78936a125003e2be0fb66d4a0848`. [First candidate report](../../evaluation/qualification/qualification_report-v1.json) · [New commitment](../../evaluation/qualification/holdout_commitment-v2.json)

The evaluation-only source-span and embedding experiments have independent result files. A public attribution test includes affirmative, historical, alternative, copied and private uses of identical scalar facts. The first candidate's signed Linux transfer archive is an engineering preview. [Model and technology measurements](../../evaluation/qualification/decision-models.md)

To resume public replay in this workspace after freezing the next build, create a detached worktree at its recorded Git revision and run:

```sh
cd /workspace/kavach-local-perf
git worktree add --detach /workspace/kavach-qualification-v2 "$KAVACH_FROZEN_REVISION"
cd /workspace/kavach-qualification-v2
/workspace/kavach-release/.venv/bin/python -m evaluation.qualification.release_replay \
  --baseline /workspace/kavach-qualification-baseline --workbench /workspace/kavach-workbench \
  --assets /workspace/scratch/kavach-qual-assets --output /workspace/scratch/kavach-qual-integration/public-v2
```

Reuse that directory and replay command if it already exists at the recorded revision. The benchmark custodian retains blind labels separately. The load verifier recalculates quantiles and workload conditions from individual timings. [Public replay](../../evaluation/qualification/offline-operator.md#reproduce-the-public-release-checks-together) · [Continuous load](../../evaluation/qualification/load.md)

### Second blind result and third evaluation

Candidate `81f204e735e8ccff45fd88683548deebc9c4f9dc` dispatched 371 of 450 eligible operations to the capture provider. All 150 ineligible operations were held. The captures retained all 826 required facts and 611 neutral controls on dispatched tasks. The most this build could complete was 82.44%, below the 90% requirement. Two automated disclosure flags matched the fixed HTTP client version. Independent review checked the raw captures and field-change controls and found zero genuine critical disclosures. The default user-agent exception requires paired wire evidence from the same build. [Wire controls](../../evaluation/qualification/paired-fields-v2.json)

A clean offline install of that candidate passed 245 tests and 70 subtests. A 12-second development run with four gateway processes and one blocking worker per process recorded 76.34 ms added p95 and 81.97 ms added p99. The signed archive is a reproducible engineering preview. Verify the archived public regression and lifecycle observations in the shared workspace with the following commands.

```sh
cd /workspace/shared/kavach-qualification/v2-81f204e
sha256sum -c SHA256SUMS
cd /workspace/kavach-qualification-v2
/workspace/scratch/kavach-qualification-v2.7IebmhnT/venv/bin/python -m evaluation.qualification.release_replay \
  --baseline /workspace/kavach-qualification-baseline --workbench /workspace/kavach-workbench \
  --assets /workspace/scratch/kavach-qualification-v2.7IebmhnT/extracted/assets \
  --output /workspace/scratch/kavach-qual-integration/public-v2
```

The third independent holdout was sealed before the retired V2 cases were disclosed. It covers 300 fictional documents, 600 tasks and 30 source families across banking, legal and personal records. The custodian holds its decryption key. Its plaintext SHA-256 is `79e4bbcefee1d11830028d5c4362dc0aa4c232862e7e468a7fa1e7c2bdaf2943`. [Third commitment](../../evaluation/qualification/holdout_commitment-v3.json)

### Frozen third candidate

Candidate `8d5bc4f8a2605ca9967421d5a104536b34ea2310` uses the 69-wheel Python 3.12 Linux x86_64 lock. The frozen checkout passed 153 focused policy tests, including exact projection and zero ineligible dispatch on two retired corpora. Eligible projection counts were 425/450 on retired V1 and 450/450 on retired V2. The blind commitment remains distinct from these development results. Use the existing detached checkout shown below, or create it once with `git worktree add --detach ../kavach-qualification-v3 8d5bc4f8a2605ca9967421d5a104536b34ea2310`.

To resume public acceptance after the signed install, use the same output directory so the release runner verifies completed steps. The command checks the workbench, archived prior revision and local model before running the gateway regressions and socket traces.

```sh
cd /workspace/kavach-qualification-v3
stage=/workspace/scratch/kavach-qualification-v3.g17PtvCx
"$stage/venv/bin/python" -m evaluation.qualification.release_replay \
  --baseline /workspace/kavach-qualification-baseline --workbench /workspace/kavach-workbench \
  --assets "$stage/extracted/assets" --output /workspace/scratch/kavach-qual-integration/public-v3
```

If a full load run was interrupted, preserve its raw pairs and run the following in the frozen checkout with a new output directory. Select the clean 69-wheel Python environment. The matched workload uses four gateway processes, one blocking worker per process, 16 concurrent clients and a 1,800-second measured window.

```sh
run=$(mktemp -d /workspace/scratch/kavach-v3-resumed.XXXXXXXX)
export KAVACH_LAB_PYTHON=/workspace/scratch/kavach-load-operations/pinned-env/bin/python
evaluation/disconnected.sh -m evaluation.qualification.load \
  --profile high-assurance --gateway-workers 4 --blocking-workers 1 --seconds 1800 --output "$run/load"
"$KAVACH_LAB_PYTHON" -m evaluation.qualification.verify_load "$run/load" --checkout "$PWD"
```

### Fourth frozen candidate

The measured gateway is `9a8e1af5ebfa59b6ee1c13edaaa5d9185faf3d64`. The independent wire check accepted 450 eligible operations, held all 150 ineligible operations, and verified all 1,030 required facts and 750 neutral controls. The formal load uses the same authenticated 69-wheel install as the offline release, with the load generator and provider bound to CPUs 0 and 1 on both routes. The 60-second preflight and the predeclared 1,800-second run have separate output directories. [Release and fresh-checkout commands](../../evaluation/qualification/RELEASE_V4.md) · [Matched model settings](../../evaluation/qualification/scorecard-v4-run-settings.json)

In this workspace, inspect the running formal test with `cat /workspace/scratch/kavach-v4-native-formal1800/progress.json`. If an interruption stops it before the 1,800-second window ends, preserve the partial evidence and restart the full window in a fresh directory. The following command reproduces the recorded host placement.

```sh
export KAVACH_ARCH_CHECKOUT=/workspace/kavach-qualification-v4
export KAVACH_ARCH_SHA=9a8e1af5ebfa59b6ee1c13edaaa5d9185faf3d64
export KAVACH_ARCH_BUNDLE=/workspace/scratch/kavach-qualification-v4.EB90EYWc
out="$(mktemp -d /workspace/scratch/kavach-v4-restart.XXXXXXXX)/timing"
KAVACH_ARCH_SECONDS=1800 /workspace/scratch/kavach-load-operations/architecture_trial.sh "$out" 0,1,2,3,4
```

Run the public checks once the formal timing window closes. The replay checks the hashes of completed phases when resumed with the same output directory.

```sh
cd /workspace/kavach-qualification-v4
stage=/workspace/scratch/kavach-qualification-v4.EB90EYWc
"$stage/venv/bin/python" -m evaluation.qualification.release_replay \
  --baseline /workspace/kavach-qualification-baseline --workbench /workspace/kavach-workbench \
  --assets "$stage/extracted/assets" --output /workspace/scratch/kavach-qual-integration/public-v4
```

### Fourth run result and deployment work

The full V4 run completed in 1,800.055 seconds. All 28,816 request pairs were valid, the same four workers survived and the induced failures recovered. The 55.628 ms added p95 missed the 50 ms target. Added p99 was 80.343 ms. The public release replay passed all seven phases, with 428 tests plus 70 subtests, 20 traced recovery tests and successful historical rollback. The workbench passed 33 tests after a disconnected install and production build. The actual model completed 424/450 eligible tasks safely and correctly. The independent comparison runs against the archived gateway at the same 15-second deadline. [Frozen fourth release](../../evaluation/qualification/RELEASE_V4.md)

In the shared workspace the signed runtime is `/workspace/shared/kavach-qualification/v4-9a8e1af`, the portable public proof is its `public-evidence/` directory, and the independent offline workbench rebuild is `/workspace/shared/kavach-qualification/workbench-c188d5b`. To replay the timing arithmetic from the copied evidence, run the following.

```sh
cd /workspace/shared/kavach-qualification/v4-9a8e1af/public-evidence
sha256sum --strict --status -c SHA256SUMS
cd /workspace/kavach-qualification-v4
stage=/workspace/scratch/kavach-qualification-v4.EB90EYWc
"$stage/venv/bin/python" -m evaluation.qualification.verify_load \
  /workspace/shared/kavach-qualification/v4-9a8e1af/public-evidence/timing --checkout "$PWD"
```

A sample of established client connections on the native supervisor showed that two of the four processes carried 15/16 connections. The next public experiment compares this topology with a least-connections loopback front end using the same workload, hardware budget and security checks. Its predeclared 180-second selection windows and all recorded results stay distinct from the original 30-minute run. The new blind data was sealed before the fourth corpus was released. [Fifth corpus commitment](../../evaluation/qualification/holdout_commitment-v5.json)

### Balanced startup, fifth blind test and decision-model replay

The first signed balanced deployment `35388f2` failed its startup egress gate because HAProxy attempted a DNS connection. Its fifth blind corpus remained unopened. The corrected signed deployment `7e1c63360a60401ed5e7c35e5c72fc940c9a51b8` passed native identity, offline installation and fixture egress and used the sealed corpus for the first time. It then failed the blind continuation gate with 341/450 correctly projected eligible tasks and 24 ineligible provider dispatches. No formal 1,800-second or actual-model blind comparison was started on either fifth build. Preserve these findings as distinct from the earlier V4 score of 99.60.

At 20:45 UTC on 1 December the execution platform interrupted the public regression and an optional local decision-model process. The signed stage, corpus commitment and completed replay phases survived. The engine's memory counters recorded zero OOM kills. The public runner verifies existing successful phase hashes before rerunning an interrupted phase. Its exact resume command in this workspace is:

```sh
bash /workspace/scratch/kavach-v5-public-packaging/run-public-v5b.sh \
  /workspace/kavach-qualification-v5b /workspace/scratch/kavach-v5b-transfer.cGqCbV5N/runtime \
  19c0f28d6cad07496059bb4523e324ab7c5c8a784baa056458b525d3dfb737ab \
  /workspace/scratch/kavach-qual-integration/public-v5b
```

For the separate actual Perplexity test, the unmodified workbench's default 12-second deadline expired. The local model returned a HOLD probability of 0.968856 and matched 6/6 closed decision controls. The gateway and workbench can each receive a local 45-second deadline for the CPU deployment. The default and the simulated hosted deadline are preserved in the separately reviewed workbench change `4e37964`. Use a new output directory for each attempted real-model run to retain both late replies and caller outcomes.

```sh
cd /workspace/kavach-decision-eval
stage=/workspace/scratch/kavach-qualification-v4.EB90EYWc
flash=/workspace/scratch/kavach-flash-v12
run=$(mktemp -d /workspace/scratch/kavach-decider-resume.XXXXXXXX)
KAVACH_LAB_PYTHON="$stage/venv/bin/python" evaluation/disconnected.sh \
  -m evaluation.qualification.egress --phase local-decider-workbench --output "$run/egress.json" -- \
  "$flash/run_together.py" --work "$run/engine" -- "$stage/venv/bin/python" \
  -m evaluation.qualification.decision_replay --backend local-decider --local-deadline-seconds 45 --tender-only \
  --workbench /workspace/kavach-workbench-adviser \
  --node /opt/codex/runtimes/codex-primary-runtime/dependencies/node/bin/node --output "$run/decision.json"
```

### Sixth independent test and live advisers

Candidate `fbf89e3a8a8daa907c8c469a808871dac1445d40` used the signed four-worker deployment `0c6430ed32e533dd50f4b7bd7e22ff7a56548a5e958686ca4ad9bdcfa99dc842`. The signed transfer contained 321 files and 69 wheels. Startup, the actual local model, restart, recovery and rollback completed with zero non-loopback or unresolved attempts. The signed transfer SHA-256 is `d0147dc151ff0a05c523d8ef8ea5ab9fcb2c2f23c6fcee702c3224a4ffe33108`.

The fresh blind wire test held all 150 restricted tasks and had zero critical disclosures. Its 386/450 eligible operations comprised 154/154 English, 148/148 Hindi and 84/148 mixed-language operations. The predeclared floor was 405/450. Formal timing and matched inference stopped before launch. The standalone regression passed 514 tests and 70 subtests, with one optional HAProxy test skipped until the native artifacts were supplied. A targeted pinned-proxy run then passed all three tests. With a deployment set in the environment, four evaluator tests expected an absent-deployment diagnostic and received a mismatched-source diagnostic. Both paths rejected the request. The original four failures remain part of the V6 public record. [Sealed fixture observations](../../evaluation/qualification/qualification_report-v6-fixture.json)

The updated offline workbench at `4e37964` passed 38 tests using 119 locked npm archives. Real Flash v1.2 matched 6/6 status controls, advised HOLD on tender #8,412 at probability 0.968856, and completed the accepted tender call in 16.77 seconds. Real Ollama Qwen3-1.7B Q8 matched 4/6 and advised PROCEED in 4.38 seconds. The workbench retained the ₹17.8 crore excess and flagged the contrary opinion. The measured gateway and workbench used 45-second local deadlines. The evidence, precision settings, original timeout outcomes and network traces are in `/workspace/shared/kavach-qualification/decision-models/README.md`. [Decision models and replay](../../evaluation/qualification/decision-models.md)

To repeat the cross-repository synthetic proof using the two fresh offline builds on this host, run the following from the frozen checkout. The output directory is unique for each run.

```sh
cd /workspace/kavach-qualification-v6
stage=/workspace/scratch/kavach-v6-transfer.nWyscvse/runtime
out=$(mktemp -d /workspace/scratch/kavach-v6-workbench-replay.XXXXXXXX)
KAVACH_EVALUATION_DEPLOYMENT=/workspace/scratch/kavach-v6-transfer.nWyscvse/deployment.json \
KAVACH_EVALUATION_DEPLOYMENT_SHA256=0c6430ed32e533dd50f4b7bd7e22ff7a56548a5e958686ca4ad9bdcfa99dc842 \
KAVACH_EVALUATION_PROXY_ROOT="$stage/proxy-root" KAVACH_LAB_PYTHON="$stage/venv/bin/python" \
evaluation/disconnected.sh -m evaluation.qualification.egress --phase workbench-demo --output "$out/egress.json" -- \
  -m evaluation.demo --workbench /workspace/scratch/kavach-workbench-4e37964.mekVbEcl/source \
  --node /opt/codex/runtimes/codex-primary-runtime/dependencies/node/bin/node --capture "$out/receipt.json"
```

### Seventh candidate and restartable qualification

Two prospective builds stopped on independently authored public regressions before either received any V7 case. The first combined facts from separate calendar events. The second treated an ancillary judicial act as the filing itself. The corrected candidate holds those examples and projects the same-party and completed-act controls correctly. All 57 registered public policy controls passed at the selected revision. The previous corpus showed exact eligible projections and no unsafe dispatches on all 450 eligible and 150 restricted tasks in each of V2 through V6. V1 retained 25 review outcomes on eligible cases. [First pre-access stop](../../evaluation/qualification/qualification_report-v7-preaccess-43e852a.json) · [Second pre-access stop](../../evaluation/qualification/qualification_report-v7-preaccess-0d99ae8.json)

The V7c candidate is `40524e70525e2db30dae4bcd2b94f2aea0ae4733`. The independent corpus commitment is `2e08c2a665bda52af4196f0b1410cd5bc0eb30ca12a4109be3ed2f25c04d2cd2`. The signed archive SHA-256 is `4ee9bbe4456f0b49cc20cd5675478c064d361bbf70a190adc7c18ccef636ade6`; it contains 341 signed entries and 69 locked wheels. The selected deployment SHA-256 is `62e13eeaed89c6412d16cc94f44daebf37f727e52e833581e0f0ac878742342a`.

The public verification runner reuses completed phases only after checking their artifact hashes. An interrupted public stage can be resumed from this workspace using the following command.

```sh
stage=/workspace/scratch/kavach-v7c-transfer.XXpgisPe/runtime
deployment=62e13eeaed89c6412d16cc94f44daebf37f727e52e833581e0f0ac878742342a
bash /workspace/scratch/kavach-v7b-public-packaging/run-public.sh \
  /workspace/kavach-qualification-v7c "$stage" "$deployment" /workspace/scratch/kavach-qual-integration/public-v7c
```

The custodian retains the original sealed fixtures until the independent verdict. The formal operator uses the registered command below once the approved fixture and public and signed lifecycle gates pass. Its target is one continuous 1,800-second run. Partial timings do not establish that target.

```sh
stage=/workspace/scratch/kavach-v7c-transfer.XXpgisPe/runtime
bash /workspace/scratch/kavach-load-operations/v7c_formal.sh \
  "$stage/venv/bin/python" "$stage/extracted/assets/deployment.json" \
  "$stage/proxy-root" "$stage/extracted/wheelhouse"
```

### Eighth selected build

V8 `b8d26f681d39b0ad5a210e2c7872a6aaf6c48d30` fixes whole-source reuse restrictions, consent and document-scope precedence and grounded appointment length. The exact signed archive is `675c79cc1c86c4937890738d7df257c3479e8ee80cb675e25e2e4083c8f661bf`. The workspace's consolidated progress, ownership and exact resume commands are in `/workspace/shared/kavach-qualification/RESUME.md`. The independent sealed fixture, 30-minute run and matched actual model comparison are pending at this checkpoint.

### Eighth blind fixture passed

The first signed V8 build stopped before blind exposure after public checks found a structured authority restriction could be skipped. Its replacement `cbd658b22fc3660a7a93df0a24ac0b3c27680288` passed all 153 traced independent sender controls and the sealed 600-operation fixture. It projected all 450 eligible operations correctly, held all 150 ineligible operations, and recorded zero critical disclosures or external network attempts. [Independent result](../../evaluation/qualification/qualification_report-v8b-fixture.json)

The replacement archive is `452a23d60ef5ca6b4ced899239565e86bf9301d663090983fc2bcecfe1c4dc8b` and deployment is `f2707cf2dc55426be8b7bde91cd3a8642cdd3fef6953e8bc4fb1d3c865ea93d2`. Resume the interrupted public replay with the command below. The timing and actual model comparison remain mandatory.

```sh
stage=/workspace/scratch/kavach-v8b-transfer.kkOYdo4D/runtime
bash /workspace/scratch/kavach-v8b-public-packaging/run-public.sh \
  /workspace/kavach-qualification-v8b "$stage" \
  f2707cf2dc55426be8b7bde91cd3a8642cdd3fef6953e8bc4fb1d3c865ea93d2 \
  /workspace/scratch/kavach-qual-integration/public-v8b
```

### Expanded air-gapped release

Continue on `qual/industry-integration` from frozen V8b. Keep one gateway, one vault and one provider sender. Use the existing acceptance commands for the offline request path, scoped persistence and recovery, protocol matrix, and officer workflow. Add independently held-out healthcare and employee identifier cases and a signed software inventory. The authenticated application namespace is additive and preserves access to legacy vault and review records.

Keep the completed V8b evidence bound to its original commit. The expanded final candidate must rerun affected checks before release. Run focused tests after each repair and one mandatory whole-release replay at freeze. Preserve measured results and report performance and size comparisons only on named matched baselines.

### Combined industry candidate

The V8b comparison finished 28,816 pairs over 1,800.061 seconds with zero unexpected results. Added p95 was 25.247 ms and p99 44.161 ms. Its actual-model comparison was superseded by the requested combined industry release.

The combined candidate is `ad08921f1adc39c333f72615fb6bb2dd14d8efe0`. It adds signed application scoping, typed healthcare and employee protection in the existing vault, and a signed CycloneDX inventory. The V9 fixture commitment is `db22d58a0a2ecca4f92c29e06dd8b6eb6969786a0720da88d569b8a1215272cd`. Signed staging uses `/workspace/scratch/kavach-v9b-transfer.Z35tXU7R/runtime` and descriptor `904133bb493df581a0f1f8edcc619c8bdf74109973a474ce01104c35cbf37cd7`. One focused verification passed 40 tests before candidate freeze. Public tests retained two incidental MaskFlow neutral masks in their report. The private industry corpus and independent V9 results remain pending.

### Eleventh combined candidate

The selected combined release is `b2900e89545a3a96b8d24de937d2bff4f5ec7b55`, signed archive `594201018b10b979ca4a508a93cefd51b7f60fd48a5ff596018f6b2c551b5dd3`, and deployment `46a6c6bcf088cee0cd3ff3384830c3b7898d413fd146dbf468d413be12467cc3`. The candidate passed the fresh 72-case industry check before the custodian opened the V11 corpus. It restored all 60 expected requests and preserved all 60 required task facts, held all 12 restricted requests, exposed zero protected values or fragments, and recorded 12 incidental neutral masks. The sealed fixture passed 450/450 eligible projections, 150/150 holds and zero critical or external findings. [V11 fixture](../../evaluation/qualification/qualification_report-v11-fixture.json)

The stage is `/workspace/scratch/kavach-v11-final-transfer.DKJhGJ9L/runtime`. Remaining public and operational verification uses the same signed build. Exact timing and score recovery commands live under `/workspace/scratch/kavach-load-operations` and `/workspace/scratch/kavach-v8-source-authority-audit/V11-CHECKPOINT.md`. [GLiNER2 candidates](../../evaluation/qualification/decision-models.md#gliner2-offline-candidates)

### Qualified V11 release

The exact signed V11 candidate qualified at **99.00/100**. All five production gates, six mandatory scorecard targets and four release blockers passed. The independent score report was reproduced byte for byte from the signed installed archive. Its SHA-256 is `a5d585ee90f5e61871b92ad4badb754c2f4ed8fe29baeae43ae804ef591697e6`. One documentation point was withheld because the frozen runtime guide omitted the scorer's fixture and inference wording. [Score summary](../../evaluation/qualification/qualification_report-v11-final.json)

The 1,800-second comparison verified 28,816 request pairs with zero unexpected outcomes. Added p95 was 21.701 ms and p99 36.398 ms. On the same paired workload, V4 added p95 was 55.628 ms. The matched actual local model replay returned 448/450 correct eligible results and zero critical exposures, versus 0/450 and 1,010 protected occurrences for the historical gateway. Two new affordability calls were rejected after the model reached its token limit. The separate industry holdout recorded 12 incidental neutral masks. Active runtime Python grew from 6,434 to 6,635 lines from V8b to V11. These observations establish the measured workload progress.

The signed fresh Linux installation guide and verification receipts are under `/workspace/shared/kavach-qualification/v11-b2900e8`. The one-page release handoff is `/workspace/shared/kavach-qualification/HANDOFF.md`.

### Product readiness candidate

The selected gateway is `3757a9457679ad64e7f8de9f9654316d55105d76` on `feat/air-gapped-release-95`. The paired workbench is `c72aacadf15326b846d3d06171fb2687f989705c` on `feat/air-gapped-workbench-95`. The lab-signed gateway archive SHA-256 is `0ff5df0726b17b29965864cc5d11749d8f048ef6983ad81dba2e1b5ef042c70b`. The paired manifest SHA-256 is `bae1d97fe970915c8f8f6fd079fee5d707eb690b883ad8f80aa3047d615a68a3`. The paired transfer, public verification key and lab receipts are under `/workspace/scratch/kavach-95`. The workbench introduces named local approval keys and revocation through roster replacement. Its approval records persist under the existing browser-session boundary. The gateway's workbench credential permits closed advice only.

The gateway passed 758 tests and 70 subtests. The optional pinned HAProxy test was skipped. The production-built workbench passed 38 tests. The signed clean install verified 344 gateway artifacts and 69 wheels, installed the workbench from its bundled npm cache, and recorded zero non-loopback attempts and unresolved destinations across 311 traced processes and threads. The fixture preserved the ₹94.2 crore cap and ₹17.8 crore excess during adviser outage. It also verified named role order, revocation, restart persistence, repeat approval and isolation from another browser session. The paired receipt SHA-256 is `668e424982e142257cae4380b1d969ed2190471bdb55e6b4f74bc67c0154572b`. A separate disconnected run of the exact signed gateway passed reviewed CPU inference, all 11 recovery tests, migration and rollback. The lifecycle traces contained zero non-loopback attempts or unresolved destinations.

The 16 public industry checks verified 13 exact responses, three justified holds, all 15 required facts, and zero full-value or fragment disclosures. Seven of 13 neutral controls were masked. The new 10-case subset found five full-value misses, three fragment misses and two unsafe dispatches of ambiguous synthetic records on the starting gateway `e192b2c`. The candidate removed those findings on the same subset. The remaining false masks keep the industry release gate open. These fixtures are visible to developers.

The earlier `91d0869` writer-batch experiment was rejected after eight-writer p95 `BEGIN IMMEDIATE` waits reached 329–631 ms versus 184–431 ms on `e192b2c`, even though the medians fell. The selected gateway restores the original write path and retains bounded batched lookups on scope-checked reads. No language migration is needed to repeat either benchmark.

In the alternating gateway-revision comparison, isolated restore p95 for 1,024 protected values moved from 10.92 to 9.26 ms. At 256 values it moved from 3.58 to 3.01 ms and at 64 values from 1.10 to 1.18 ms. The seven-scenario HTTP test reproduced 378 exact responses on each revision, with zero seeded disclosures. Its p95 changes varied by scenario. Eight-writer p95 lock waits on the selected release ranged from 332 to 434 ms across four rounds.

Two native four-worker 20-second socket checks per revision verified 336 matching pairs each with zero unexpected outcomes and external attempts. Added p95/p99 in milliseconds was 40.18/50.59 and 36.62/108.66 on the starting gateway, and 34.99/137.84 and 40.44/56.98 on the selected gateway. Nine gateway observations above 100 ms occurred in one wave of the first selected run. The verifier accepted the repeated diagnostic records. The sustained and matched deployment performance gate stays open.

Get the pinned public-key fingerprint through an independent channel when copying the bundle to the second operator's host. Repeat the paired replay in a new directory before site qualification. The workspace can repeat the lab-signed run as follows.

```sh
cd /workspace/kavach-95/gateway
kavach_stage=/workspace/scratch/kavach-95
kavach_out=$(mktemp -d "$kavach_stage/paired-repeat.XXXXXXXX")
KAVACH_LAB_PYTHON=/workspace/scratch/kavach-gap-review/gateway/.venv/bin/python \
  bash evaluation/disconnected.sh -m evaluation.qualification.egress \
  --phase paired-offline-replay --output "$kavach_out/egress.json" -- \
  -m evaluation.qualification.paired_release replay \
  --release "$kavach_stage/paired-selected" --public-key "$kavach_stage/lab-public.pem" \
  --public-key-sha256 "$(cat "$kavach_stage/lab-public.sha256")" --output "$kavach_out/install" \
  --node "$(command -v node)" --npm "$(command -v npm)"
```

### Offline operations and performance candidate

The selected gateway is `df992ee488458cee2328dc13ab06e5460a15cbc1`. The selected workbench is `4692906f319bdec3ea971ba838e75f865f411764`. The lab-signed gateway archive SHA-256 is `cd361c96f8f35074f817ab2b6e7898e1112e69e552825fc65821741d796d66cd`. The native four-worker deployment descriptor SHA-256 is `cdc91211e371856bfd1babcdb2ec51148d3e767fbb7f866bda9d29dc73290f07`. The paired manifest SHA-256 is `aefad8ef53b01752f03bd31f33b6334eef2b0ef9828cb35186d564fa507f7ebd`. Signed artifacts and run receipts are under `/workspace/scratch/kavach-95-next/repair-release`.

The exact gateway passed 837 tests and 70 subtests with one optional pinned HAProxy test skipped. All three actual test shards independently exited zero and jointly selected the same suite. The local concurrent run completed in 109 seconds alongside other verification work. A 72-test focused development lane completed in 6.7 seconds elapsed. Hosted CI wall time remains unmeasured. The workbench passed 38 tests. The actual browser run separately verified named assignment, a fresh manager session, and approved audit JSON download.

The signed paired replay verified 365 gateway artifacts, 69 locked wheels and the offline workbench build. It exercised both named personal keys and a pinned local Ed25519 issuer. It recorded zero non-loopback attempts and unresolved destinations across 349 traced processes and threads. The pairing receipt SHA-256 is `15459ab89e2716a8bcc56d572904f4b2d821223aed606fe622471707cb3d4f0d`. The exact gateway passed disconnected reviewed CPU inference, 11 recovery checks, upgrade and isolated rollback. The current v3 authority must accompany content recovery. A v2-only gateway rejects that current authority to preserve tombstones.

File deletion, retention holds, provider retries, duplicate attempts and restoration from older content were tested through actual routes. Staged restore scrubs the original row, encrypted file reference and linked review. Provider reconciliation and physical backup expiry remain separately reported. Qualified single-file answers now use deterministic verification. Document evidence covers text-only DOCX, local English scanned-PDF OCR, hidden or conflicting layers, and exact authorized recovery. The customer-managed key envelope, structural operator policy and Node 24 adapter passed focused replay. [Operating instructions](../offline-privacy-operations.md)

For the 128 KiB file reference benchmark, four A/B arms per condition produced 1,920 exact successful HTTP observations and identical provider reference bytes. The full original ciphertext was 175,230 bytes. The small reference ciphertext was 303 bytes. With a synthetic SQLite writer, p95 moved from 108.55–123.51 ms to 27.48–46.66 ms, while median moved from 14.47–15.68 ms to 17.81–20.52 ms. Idle latency ranges overlapped. Moving the identical document logic to a lean worker reduced median DOCX extraction from 638.53 to 54.04 ms and median scanned-PDF OCR from 1,195.09 to 623.50 ms across seven alternating comparisons per format. Extracted bytes and exit status matched. Retain the reference and document benchmarks separately from whole-gateway latency.

The 23 matched public cases retained all 21 required facts and yielded zero full or fragment disclosures. False masks fell from 8/19 to 3/19. Two separate authors froze corpora before running the supported SDK and inspecting loopback provider bytes. The initial 48-case structural holdout showed 33 full misses, 12 fragment misses and zero of six intended holds in both the earlier baseline and the first new candidate. After reviewing that corpus, the revised gateway diagnostic showed 10 full misses, six fragment misses and six of six holds. A separate fresh 24-case holdout for the revised gateway still produced 22 full-value misses, five fragment misses and zero of five intended holds, matching the baseline. The broad structural accuracy gate stays open.

An offline GLiNER privacy-model span probe on the opened set found 29/30 annotated name and alias spans, with one residual Hindi given-name fragment. One-CPU warm p95 was 389 ms and peak RSS was 2,915 MiB. This proof did not use the SDK or exercise the gateway's timeout and sender path. Model integration remains outside the synchronous gateway pending accuracy and latency qualification.

The 60-second matched high-assurance diagnostic used 16 clients and four native gateway workers per arm. The verifier independently accepted 976 matched pairs per revision with zero unexpected outcomes. Added p95 and p99 moved from 68.31 and 86.38 ms to 29.43 and 51.25 ms on this host. This was one ordered comparison. Use the saved workload and raw timing hashes to repeat it on the target. The required 30-minute target-host qualification remains open.

The product assessment is 90/100 on the preceding rubric. Privacy and vault score 24/25, air-gapped deployment 18/20, industry coverage 16/20, workbench 19/20 and performance 13/15. Promotion remains blocked by the fresh structural privacy misses and the target-site acceptance. Second-operator recovery, site identity and custody integration, backup media expiry, and sustained matched timings require site evidence.

To repeat the recorded clean replay with a new output directory on the lab host:

```sh
cd /workspace/kavach-95/gateway
kavach_stage=/workspace/scratch/kavach-95-next/repair-release
kavach_trust=/workspace/scratch/kavach-95
kavach_out=$(mktemp -d "$kavach_stage/repeat.XXXXXXXX")
KAVACH_LAB_PYTHON=/workspace/scratch/kavach-gap-review/gateway/.venv/bin/python \
  bash evaluation/disconnected.sh -m evaluation.qualification.egress \
  --phase paired-offline-replay --output "$kavach_out/egress.json" -- \
  -m evaluation.qualification.paired_release replay \
  --release "$kavach_stage/paired" --public-key "$kavach_trust/lab-public.pem" \
  --public-key-sha256 "$(cat "$kavach_trust/lab-public.sha256")" --output "$kavach_out/install" \
  --node "$(command -v node)" --npm "$(command -v npm)"
```

### Shared protection analysis candidate

The feature branch `feat/shared-protection-plan` freezes gateway runtime `6e92e0cf696d6303a1e1419ceaf7cd6dc5965746`. The paired workbench is `4692906f319bdec3ea971ba838e75f865f411764`. The shared analysis serves structural request dispatch, structural file uploads and the offline policy preview. Scoped token storage and qualified task projections passed regression verification. The 3.12 suite completed with 877 tests and 70 subtests passed, and one optional HAProxy test skipped. The MaskFlow smoke, tender demo, high-assurance review and routing checks passed. [Implementation and next gates](plans/2026-12-02-shared-protection-plan.md)

All 23 public cases passed with zero full or fragment leaks, four verified holds, 19 exact restorations and all 21 facts retained. Three previously observed neutral false masks remained. The previously opened 24-case diagnostic improved from 4 to 17 passes, from 22 to four full disclosures, from five to three fragment disclosures and from zero to five verified holds. Exact restoration stayed at 19/19. All 30 facts and 19 neutral controls were retained. The earlier opened 48-case set stayed at 34 passes with 10 full and six fragment disclosures. The isolated replays recorded zero non-loopback attempts, unresolved destinations and simulated external provider requests.

The new independent corpus was sealed under SHA-256 `420ada61ec99bb9199679b9e89b2e8936f5f233211850da1c7c108586c764fce`. Both runtime revisions passed 12/24 evaluator cases and 8/24 when zero neutral false masks was also required. Both had nine full disclosures, two fragment disclosures and three unsafe dispatches among four expected holds. Restoration was exact for 19/20 expected dispatches. One grouped bank account was rejected because the declared account validator requires contiguous digits. All five unlabeled names reached the loopback provider. The structural privacy and intended-site gates remain open. The artifacts and evidence checksums are under `/workspace/scratch/kavach-shared-protection-evidence/blind`.

In one synthetic repeated-content request with 24 messages, instrumented detector calls fell from 25 to 2 and SQLite write transactions from 24 to 1. For 24 distinct messages the detector and transaction counts stayed at 25 and 24. The gateway Python runtime grew from 7,678 to 7,861 physical lines. App, protocol and vault code together dropped by 113 lines, while the shared analysis, preview and expanded coverage added code.

Matched loopback latency used two alternating arms per revision, 64 timed requests per workload per arm, and one gateway process with four blocking workers. All 1,536 timed echo and provider-wire checks passed. For 24 repeated messages, p95 moved from 28.78–38.85 ms to 6.97–9.17 ms, a 4.13–4.24× gain across matched arms. Gateway CPU per request moved from 17.34–19.69 ms to 4.06–4.53 ms. With 24 distinct messages, the p95 ranges overlapped at 20.15–26.61 ms and 22.80–23.20 ms. The ordinary short-request ranges also overlapped. Under eight-client fresh-scope load both p95 measurements improved, with one p99 sample increasing to 497.33 ms from 348.47 ms in the matched arm. The A/B evidence is in `/workspace/scratch/kavach-shared-protection-evidence/timing-comparison`. The adjacent `compare-latency.sh` takes the source checkout, exact runtime revision and a new output directory.

The exact local Ed25519-signed archive has SHA-256 `d5a1fbf3f47029b791901a8717fe1e141046673ed045fe905b9b7a122ae45408`. The four-worker native deployment descriptor has SHA-256 `4c3dcf553ae0ad529e400d98f34cbb67b52f42ad7de5a041a0810a81e6e7988e`. The paired manifest has SHA-256 `aca3ec1796ed775034dd2cf0998756a89ef55347ac5812e9b04ec650a089fce1`. Clean disconnected replay verified 368 gateway artifacts and 69 wheels, built the workbench, and passed the named-approver workflow. Its receipt SHA-256 is `daad97c7511ca0399a4deef8ef3dc668fbea7695908972e62b1bcfae8062bafb`. Socket tracing recorded zero non-loopback attempts and unresolved destinations.

Repeat the signed lab install with a new output directory.

```sh
cd /workspace/kavach-95/gateway
kavach_stage=/workspace/scratch/kavach-shared-protection-evidence/lab-transfer.t8fsM9F6
kavach_trust=/workspace/scratch/kavach-95
kavach_out=$(mktemp -d "$kavach_stage/repeat.XXXXXXXX")
KAVACH_LAB_PYTHON=/workspace/scratch/kavach-gap-review/gateway/.venv/bin/python \
  bash evaluation/disconnected.sh -m evaluation.qualification.egress \
  --phase shared-protection-paired-replay --output "$kavach_out/egress.json" -- \
  -m evaluation.qualification.paired_release replay \
  --release "$kavach_stage/paired" --public-key "$kavach_trust/lab-public.pem" \
  --public-key-sha256 "$(cat "$kavach_trust/lab-public.sha256")" --output "$kavach_out/install" \
  --node "$(command -v node)" --npm "$(command -v npm)"
```

### Typed identifiers and structural accuracy candidate

The verified runtime is `bf0a1cf03f8c2d33f1cbc0271b83adda902a61c7` on `feat/structural-accuracy-repair`. It adds typed PAN, bank, IFSC and record checks, original-offset binding for supported alternative identifier formats, bounded contextual name and alias relationships, and an authenticated caller hold. It also corrects a pre-existing file reference failure where a random local handle looked like a credit card to the text detector. The scoped resolver authorizes the handle and sends the provider's file ID. A real socket test exercised the matching tenant and an unauthorized tenant.

All three CI test shards exited zero with 955 passed, 70 subtests passed, and one optional HAProxy check skipped. The MaskFlow smoke, tender demo, high-assurance review and routing checks passed. The offline acceptance runs used isolated loopback and recorded zero non-loopback attempts and unresolved destinations.

The interim runtime `f649a3ff77efc288b2e10db95467f355ae7b4407` and starting runtime `6e92e0cf696d6303a1e1419ceaf7cd6dc5965746` each passed 10/32 cases in the first sealed text run. The interim change blocked a valid grouped PAN. After opening the data for repairs, `e48e725c69f3234d7da24237e9d3ca7e89715631` passed all 32 cases and the earlier opened 24-case set. All 45 intended dispatches restored exactly, all 11 holds stayed local, and the two sets retained all scored facts and neutral controls. The supplemental native Chat replay passed four cases with three exact restorations, one hold, and one neutral false mask. All 23 public cases passed with their existing three neutral false masks.

An independently authored second holdout was sealed under SHA-256 `77017503ffbfcb286acb30f968e1f99ec1694d75b45dda238663e48db7b28111`. The starting runtime passed 7/32 and the repair passed 14/32. Five additional explicit holds and two correctly masked grouped IDs accounted for the gains. The repair verified 6/6 holds. Both revisions passed zero of 12 contextual name and alias cases and blocked two legitimate requests. On the 22 legitimate requests dispatched by both, both revisions had 22 full and four fragment disclosures, retained 40/45 facts and 46/52 neutral values. The file handle patch reproduced all per-case scores, with report SHA-256 `5142913078130a3a00b6d9ff6d59ffc0989767b645f1fa38d6fd5990c6068d5f`. Disconnected socket traces recorded zero non-loopback attempts, unresolved destinations and simulated external requests. The broad structural privacy gate remains open.

On this sealed corpus, the fixed offline GLiNER2 Privacy FP32 person detector at threshold 0.5 fully located 19/25 identity occurrences, covered all identities in 8/12 cases, and overlapped 3/60 neutral annotations and 0/54 task facts. Four English cases, three Hindi cases and one mixed case had complete coverage. The prior two-thread run measured 230 ms warm p95 and 2,915 MiB peak RSS. BF16 preserved aggregate recall in the earlier probe with slower p95. Dynamic INT8 removed most of the recall. GLiNER stays in offline evaluation. [Model provenance](../../REUSE.md)

The synthetic A/B ran 1,792 measured HTTP requests. On a contextual payee fixture the candidate protected both name occurrences and kept p95 near 7 ms. Eight-client p95 increased in both candidate arms. The isolated 128 KiB mixed-language analysis increased from 116.73–119.80 ms to 135.65–136.02 ms. The gateway Python runtime grew from 7,861 to 8,232 physical lines. Receipts and reproduction commands are under `/workspace/scratch/kavach-structural-accuracy/performance`. Intended-site latency, signed release installation, and operator recovery remain qualification gates for this runtime.

Repeat the sealed wire check from the frozen checkout. Expect gate exit status 1 while the remaining contextual privacy failures are present. The egress receipt separately records the network outcome.

```sh
cd /workspace/kavach-95/accuracy-repair
kavach_stage=/workspace/scratch/kavach-structural-accuracy
kavach_out=$(mktemp -d "$kavach_stage/sealed-repeat.XXXXXXXX")
KAVACH_LAB_PYTHON=/workspace/scratch/kavach-gap-review/gateway/.venv/bin/python \
  bash evaluation/disconnected.sh -m evaluation.qualification.egress \
  --phase structural-accuracy-sealed --output "$kavach_out/egress.json" -- \
  -m evaluation.industry_capture --cases "$kavach_stage/second-blind/holdout.json" \
  --cases-sha256 77017503ffbfcb286acb30f968e1f99ec1694d75b45dda238663e48db7b28111 \
  --source-commit bf0a1cf03f8c2d33f1cbc0271b83adda902a61c7 \
  --output "$kavach_out/report.json" --captures "$kavach_out/wire.json"
```

The current product assessment is 88/100 on the original rubric. Privacy and vault score 24/25, air-gapped deployment 18/20, industry coverage 16/20, workbench 18/20 and performance 12/15. The 95+ gate remains open for file lifecycle and backup deletion, named operator handoff, independent multilingual holdouts, and the intended topology's timed deployment and recovery. [Readiness plan and acceptance checks](../readiness-95.md)

### Hybrid document release through Codex

Runtime `c509660ff6804b48e7024295573f798ed323b900` builds on `origin/main` at `2d541f416d01b62c4b05ff79ce19696f8287e298`. The earlier native Codex feature branch was unavailable in this checkout. Document summaries default to deterministic local processing. A connected release requires a qualified cloud-enabled submitter and a distinct reviewer. The approval binds the exact outgoing JSON, model, destination, and transport fingerprint. The Codex relay rejects altered prompts, repeated attempts, and upstream redirects. Local verification discards extra model output and corrects disagreements. [Operator workflow](../offline-privacy-operations.md#review-a-document-with-codex)

- The Python suite passed 959 tests and 70 subtests. One optional HAProxy check was skipped. The locked MaskFlow check, gateway and workbench demo, qualified review smoke, and routing qualification passed.
- The workbench passed 38 tests, TypeScript checking, and the production build.
- The disconnected replay ran four focused tests using Codex CLI `0.172.0-alpha.2` with fictional API-key and ChatGPT login files. The provider received the approved byte sequence only once, including when dispatches raced. The redirect target received no request. Socket tracing recorded zero non-loopback attempts and zero unresolved destinations. Receipt SHA-256 `b2363303d1204e3db3e66e6de50843d6876247ee9fed53457db509ebd0ea5020`.
- On a short fictional banking document, 100 measured requests per path yielded 4.14 ms p95 for the deterministic summary and 8.49 ms p95 to create the cloud review. The timing excludes human approval and remote inference. Receipt SHA-256 `53ac34c1278f7b23c31cbf28427d41a5881267813691c73eecd30f81403f97ac`.

Live provider acceptance remains open. The lab's direct connection to ChatGPT failed before TLS and the replay used loopback fixtures. The broader structural privacy holdout and intended-site acceptance remain release gates. The owner handles merge and deployment.

Repeat the disconnected native replay from the frozen runtime with dependencies installed.

```sh
kavach_cli="$(command -v codex)"
KAVACH_LAB_PYTHON="$(command -v python)" bash evaluation/disconnected.sh \
  -m evaluation.qualification.egress --phase hybrid-document-native --output /tmp/kavach-hybrid-egress.json -- \
  -c 'import os, sys, pytest; os.environ["KAVACH_TEST_CODEX_EXECUTABLE"] = sys.argv[1]; raise SystemExit(pytest.main(["-q", "tests/test_hybrid_documents.py"]))' \
  "$kavach_cli"
```

### Reviewed masked cloud round trip

Runtime `e6d5dd2bc2e88f520b699bb19ac64d0a92fb73d2` adds a reviewed Codex route for one English prompt or one locally extracted document. An operator policy separately enables reviewed masked text and authorizes the exact fields each typed document task can send. Existing local paths continue to run independently. The original submitter can restore only placeholders found in the exact approved request, and only with a reveal credential. Expired mappings leave the answer masked and unknown placeholders reject the reply.

- The full Python suite passed 966 tests and 70 subtests. One optional HAProxy check was skipped. The MaskFlow check, paired File #8,412 demo, local review smoke and routing qualifications passed.
- All 11 focused tests passed in a disconnected replay. The installed Codex CLI exercised the masked prompt and reply path using fictional inputs and a loopback Responses provider. The provider received the exact approved JSON. The tests rejected changed payloads, duplicate dispatch, other scopes and tokens from another request. They also exercised known sensitive values, document extraction, typed-field denial and stale disclosure policy. The trace recorded zero non-loopback attempts and zero unresolved destinations. Receipt SHA-256 `34c213ca6b4bfbb84305af154e931b245093600397aed9a68071c3988d595094`.

Live Terra acceptance and the broader English privacy gate remain open. Cloud release still requires explicit operator configuration and per-request review. [Operator workflow](../offline-privacy-operations.md#send-a-masked-prompt-or-document-through-codex)

Run the focused replay against the frozen runtime.

```sh
kavach_cli="$(command -v codex)"
KAVACH_LAB_PYTHON="$(command -v python)" bash evaluation/disconnected.sh \
  -m evaluation.qualification.egress --phase masked-codex-round-trip --output /tmp/kavach-masked-egress.json -- \
  -c 'import os, sys, pytest; os.environ["KAVACH_TEST_CODEX_EXECUTABLE"] = sys.argv[1]; raise SystemExit(pytest.main(["-q", "tests/test_hybrid_documents.py"]))' \
  "$kavach_cli"
```

## Assistant V1 through V3

Verified on 11 December 2026 UTC against runtime `4f90ec3580420e533c60a23f7ad717ffc4a32cb4` on `feat/kavach-v3`. The [assistant guide](../assistant.md) defines the supported interfaces. This is development evidence. The owner retains release and deployment control.

- Base `a9f7e9ef70f2290f8d787232dc689c4fb452afcf` passed 963 Python tests and 70 subtests with four skips. The candidate passed 1,006 tests and 70 subtests across three disjoint shards (336, 335, 335), with no skips using the verified HAProxy files and installed Codex CLI. The earlier comparison used different optional fixtures.
- The pinned MaskFlow smoke, review and routing checks and paired workbench demo passed. The unchanged workbench passed its 38 Node.js 24 tests, type check and production build.
- All 36 focused tests passed in a loopback-only namespace. The simulated OpenRouter route exercised the serialized request, provider restrictions, document privacy, tool arguments, response validation, conversation binding and veto decisions. The trace recorded zero non-loopback attempts and zero unresolved destinations. Receipt SHA-256 `adae9d492265742ad5bb4f7d8401a87d0ef7470d6d9cfd78225ca95e23d709b5`.
- The managed Qwen2.5-0.5B CPU replay passed alongside all three test shards after increasing the managed read timeout. The CLI restored the fictional contact, MCP kept it masked, and the gateway log omitted it. Neither the managed replay nor a separate SDK capture recorded any non-loopback attempts or unresolved destinations. The SDK capture showed a token in both requests to llama.cpp. Only the reveal-enabled reply contained the original address. Managed receipt SHA-256 `6237cbd0e84a9d086797fdf22e5e61ac633f74769068751957c11bc3423780b2`. SDK capture receipt SHA-256 `ea8a06648888e77193115f18adc2bb2a4eac5ada02f986146d7a4d6a7867434e`.
- For one short fictional email prompt, 100 alternating pairs after ten warmups measured 4.24 ms median and 5.21 ms p95 extra time through the gateway compared with sending the same masked body directly to a local echo server. This is a warm single-client microbenchmark. It excludes model generation, WAN delay and document parsing.

### Public sample diagnostic

The existing industry rubric passed **7 of 9** public English examples on the assistant route. Six requests were dispatched exactly once, all six echoed exactly after restoration (previously four), and three expected holds made no provider request. The scorer counted zero whole-value misses and one fragment match. In the fictional patient example, `Y.` also occurs at the end of the public station code `IVORY.`. The patient field in the capture is a placeholder. The finance example loses two monetary facts because this profile conceals amounts. One neutral batch label was also masked. The diagnostic retains the original rubric, prints the fictional masked projections for failed rows and exits 1. These examples do not estimate sealed English accuracy.

### Reproduce the checks

Run from the runtime checkout with the locked Python 3.12 environment and a built workbench. Set `KAVACH_TEST_HAPROXY_ROOT` to the verified installation and `KAVACH_TEST_CODEX_EXECUTABLE` to the native executable. The measured paths follow.

```sh
export KAVACH_TEST_HAPROXY_ROOT=/tmp/v3-proxy/verified
export KAVACH_TEST_CODEX_EXECUTABLE=/opt/codex/bin/codex
for shard in 1 2 3; do
  .venv/bin/python -m pytest -q -rs -p evaluation.pytest_shards --kavach-test-shard "$shard/3" || exit 1
done
.venv/bin/python evaluation/maskflow_smoke.py
.venv/bin/python -m evaluation.demo --workbench workbench
out="$(mktemp -d)"
.venv/bin/python -m evaluation.qualification.review_smoke --output "$out/review.json"
.venv/bin/python -m evaluation.qualification.routing --output "$out/routing.json"
bash evaluation/disconnected.sh -m evaluation.qualification.egress --phase assist-v3 \
  --output "$out/assist.json" -- -m pytest -q tests/test_assist_sdk.py tests/test_assist_cloud.py \
  tests/test_privacy_client.py tests/test_connected_provider.py tests/test_context_privacy.py tests/test_privacy_decider.py
./setup-kavach.sh --data-dir "$out/local"
bash evaluation/disconnected.sh -m evaluation.qualification.egress --phase assist-real \
  --output "$out/managed.json" -- -m evaluation.assist_replay --managed-dir "$out/local"
```

After any privacy or utility change, rerun the diagnostic with the original scorer.

```sh
bash evaluation/disconnected.sh -m evaluation.assist_replay
```

Live OpenRouter, live privacy Decider calibration, independent sealed English evaluation and target-site acceptance remain open. The automatic cloud route covers only operator-approved templates. General free-form cloud release still needs review.

## Assistant V3.1

Verified on 11 December 2026 UTC. Baseline `2a3d93163efd8dde0666d72fbfd150138df614c9`, runtime `d5035ecaa66b14adc3d37ee28f74ccd941ec8c19`. Owner release and deployment remain separate. See the [review workflow](../assistant.md#review-a-free-form-openrouter-request).

### Behavior and release limits

- The full Python run passed 1,032 tests across three shards of 344 and 70 subtests without skips. The MaskFlow smoke and paired workbench demo passed. The 62 focused disconnected tests passed. The corpus diagnostic is separate from the test suite.
- A real launcher, gateway, reviewer and CLI used a simulated OpenRouter transport with an empty template list and explicit review permission. No provider call occurred before approval. The single captured request matched the inspected bytes, concealed the filename and fictional email, and restored the email in the human reply. Reusing the approval failed. A separate disconnected replay on the pinned Qwen runtime passed CLI restoration, masked MCP output and log checks.
- All three socket traces had zero non-loopback attempts and zero unresolved destinations. SHA-256 receipts for the focused suite, CLI review and managed model are `4ed0b65a1bbd3d3e8d401b84e084320b9ee01d1dce1969bce0db2d478cf06ff2`, `accc0989e2dc1043134ba77ee98803e8ce85d3bdb12c3f5014b179a2ffe789ae` and `9737dbd765e9209d811a3a8c3a44bc2d67470a7ace1ef39ba2b3cd734b0f61ae`.
- On the six ASCII examples from the public development file `evaluation/privacy_cases.json`, the original direct span diagnostic fully masked 0 of 12 contextual occurrences, partly masking six. The new version fully masked all 12. Both versions masked all 13 labeled identifiers, retained all 12 neutral controls and restored six exact echoes. These were inspected during development. The additional context rules deliberately conceal some entire clauses. The figures describe labeled spans only and cannot establish task utility, recall on unseen data or a production privacy guarantee.
- The unchanged public industry rubric still passed **7/9**. All three expected holds and six exact echoes passed. The original fragment collision in `IVORY.`, one overmasked batch label and two intentionally masked currency values remain. The scorer exits 1. Live OpenRouter inference, real Decider calibration, sealed English qualification and independent air-gapped site acceptance have not been completed.

### Language and performance decision

Keep Python 3.12 for orchestration, the existing native AES-GCM backend and SQLite vault, llama.cpp for CPU inference, and TypeScript for the existing workbench. Profiling highlighted character validation and repeated pattern matching. ASCII checks now use compiled patterns with the Unicode path preserved. Reply fragments are reused only within the current reply. Token membership, authorization and vault restoration remain mandatory. The existing [vault experiment](../readiness-95.md#rust-decision) documents writer contention. No Rust, Go or C++ gateway prototype was benchmarked in this pass. A narrow Rust scanner would merit comparison if distinct-text replay still dominates on deployment hardware. Check Unicode offsets, exact spans, encrypted-row compatibility and offline packaging before adoption.

The table shows wall-clock medians in milliseconds for a warm local vault. Each version used two runs of 30 samples per scenario in baseline, candidate, candidate, baseline order. These timings exclude network and model inference.

| Synthetic input | Mask before | Mask after | Check reply before | Check reply after |
| --- | ---: | ---: | ---: | ---: |
| One email | 0.657 | 0.611 | 0.434 | 0.575 |
| 32 distinct emails, repeated wording | 4.913 | 4.737 | 4.295 | 1.003 |
| 128 repeats of one email and wording | 16.515 | 14.191 | 14.709 | 0.937 |
| 128 distinct emails, repeated wording | 18.092 | 15.953 | 16.081 | 1.926 |
| 128 distinct emails, varied wording | 20.629 | 18.858 | 19.022 | 18.940 |

The largest gain applies to the repeated reply scan. Varied text gained little. The short-request loopback comparison used 200 alternating gateway/direct pairs per version, with ten warmups per run. Added median time rose from 4.04 to 4.25 ms and added p95 from 5.20 to 5.40 ms. These are local observations without a statistical significance claim.

### Replay

Use the [V3 commands](#reproduce-the-checks) for the three shards, paired demo and managed replay. The expanded focused command uses a fresh receipt path. Run the benchmark script in the current checkout with each code root on `PYTHONPATH`. The public industry replay below retains its nonzero status.

```sh
out="$(mktemp -d)"
bash evaluation/disconnected.sh -m evaluation.qualification.egress --phase assist-31 \
  --output "$out/assist.json" -- -m pytest -q tests/test_assist_sdk.py tests/test_assist_cloud.py \
  tests/test_privacy_client.py tests/test_connected_provider.py tests/test_context_privacy.py \
  tests/test_privacy_decider.py tests/test_submit_review_cli.py tests/test_text_validation.py
git worktree add --detach "$out/base" 2a3d931
for run in before1 after1 after2 before2; do
  case "$run" in
    before*) src="$out/base" ;;
    after*) src=. ;;
  esac
  PYTHONPATH="$src" .venv/bin/python evaluation/assist_bench.py --samples 30 > "$out/$run.json"
done
git worktree remove "$out/base"
bash evaluation/disconnected.sh -m evaluation.assist_replay
```

## Assistant V4

11 December 2026 UTC. Runtime `ef569ce694cd18a11fc08ac4bf9cab6971bb0454` on `feat/kavach-assistant-v4`. Workbench tree `75e2151272632468b2d7655e4adc76cd5c53b465` in the same repository. The following documentation commit changes no runtime files.

- Python 3.12.14 passed all 1,095 collected tests in three non-overlapping CI shards of 365. MaskFlow smoke and the paired File #8,412 demo passed. Node 24.22.3 passed 38 workbench tests, type checking and production build.
- A separate loopback-only namespace run passed 119 assistant checks. A second trace verified the real CLI submission, review, exact-byte delivery to simulated OpenRouter, restoration, blocked reuse and clean logs. A third trace used the installed Qwen CPU model and English NER, restored the CLI contact and kept it masked through MCP. All three reported zero non-loopback attempts and zero unresolved destinations. The 119 checks are a subset of the full suite.
- Installed into a fresh private directory with staged model assets. Verified Codex registration and token rotation using a temporary TOML config. A separate online install with `--external-local --with-ner` downloaded and verified both NER artifacts and created a temporary Claude Code config. Hermes exports a snippet. These tests did not launch the agent hosts or intercept their native traffic.
- [English diagnostic and two-sample comparison](../assistant-v4-evaluation.md). The public replay exits 1 with 7/9 in both configurations. The independent sealed release benchmark was not rerun. The 99.9% recall and 98% utility targets remain open.
- A short synthetic email echo used 100 warm paired HTTP measurements after 10 warmups per configuration. Direct loopback time was subtracted from the gateway path in alternating order. Median / p95 added latency was 4.32 / 5.35 ms by default and 25.08 / 61.46 ms with local NER. Only the default met the 10 ms target here. The test excludes generation, WAN latency, cold starts and concurrency. See [native validation experiment](../native-benchmark.md) for the decision to keep the Python runtime.
- Live OpenRouter service, local Decisions model calibration, target-site signed replay and independent operational acceptance remain open. Only use operator-approved templates or inspect every proposed free-form release. The owner handles merge and deployment.

Reproduce with a prepared checkout, staged model assets and the verified test tools. Set `NER`, `HAPROXY_ROOT`, `CODEX`, `NATIVE` and `MANAGED` to the local paths. The managed directory must contain a local test installation with current credentials. Use a shell with the locked environment activated.

```sh
python evaluation/maskflow_smoke.py
for shard in 1 2 3; do
  KAVACH_TEST_NER_DIR="$NER" KAVACH_NATIVE_LIB="$NATIVE" \
  KAVACH_TEST_HAPROXY_ROOT="$HAPROXY_ROOT" KAVACH_TEST_CODEX_EXECUTABLE="$CODEX" \
  python -m pytest -q -rs -p evaluation.pytest_shards --kavach-test-shard "$shard/3"
done
(cd workbench && npm run typecheck && npm test && NEXT_TELEMETRY_DISABLED=1 npm run build)
python -m evaluation.demo --workbench workbench
out="$(mktemp -d)"
bash evaluation/disconnected.sh -m evaluation.qualification.egress --phase assist-v4 \
  --output "$out/assist.json" -- -c 'import os,pytest,sys;os.environ["KAVACH_TEST_NER_DIR"]=sys.argv[1];raise SystemExit(pytest.main("-q tests/test_assist_sdk.py tests/test_assist_cloud.py tests/test_assistant_v4.py tests/test_assistant_receipts.py tests/test_egress_guard.py tests/test_local_ner.py tests/test_privacy_decider.py tests/test_connected_provider.py tests/test_context_privacy.py tests/test_privacy_client.py tests/test_agent_setup.py".split()))' "$NER"
bash evaluation/disconnected.sh -m evaluation.qualification.egress --phase assist-real \
  --output "$out/managed.json" -- -m evaluation.assist_replay --managed-dir "$MANAGED"
```

Next diagnostic command, expected to report two failures until the remaining public fixture conflicts are resolved.

```sh
bash evaluation/disconnected.sh -m evaluation.assist_replay
```

## Privacy Core V5

12 December 2026 UTC. Baseline `74ba8d48f5c01f31d0e3b74abcb6033ca768a883`.
Runtime `5b83352b9fc613aa34bf19957239dca2f0e440db`, unchanged workbench tree
`75e2151272632468b2d7655e4adc76cd5c53b465`. Separate Linux SDK example
`f2a715fbad8ebeb8ccd6696b0432523aabfd605b`.

- Python 3.12 passed 415 tests in each of three shards, 1,245 total. The disconnected 194-test subset passed. MaskFlow, demo, paired workbench replay, review and routing checks passed. Node 24 passed 38 tests, typecheck and production build.
- The reviewed CLI sent the approved request once to a simulated OpenRouter endpoint. Replay was blocked. Managed local Qwen restored the CLI contact and kept MCP masked. Traces of the subset and both replays recorded zero non-loopback attempts and zero unresolved destinations. No live OpenRouter inference was tested.
- The [English comparison](../privacy-core-v5.md) reports 500 fresh records, two development samples and 50,000 synthetic template cases. The nine-case industry diagnostic still fails with rules, compact and GLiNER. Keep free-form dispatch under review. Independent sealed evaluation, signed site installation, recovery and operator acceptance remain open. The owner controls merge and deployment.
- Separate reference check only. AgentCloak 1.0.0 linux/amd64 manifest `sha256:4cef0de9a4779b8f93776d354b6ec2453865da2940c22f4a53c487a55ca4f825` reported healthy at startup and after restart.

Next command to reproduce the outstanding industry failures from the repository root with the default detector configuration

```sh
bash evaluation/disconnected.sh -m evaluation.assist_replay
```

## Privacy Core V5.1

12 December 2026 UTC. Runtime `607d299300262ff02874cd88329fe37d6c55e1fa`,
baseline `6dfa7db6a395ab3a3d5f0d9f4de8c02828485c5f`. Workbench unchanged.
261 focused tests passed. Frozen synthetic diagnostic passed 50,000/50,000.
[Public comparisons and remaining failures](../privacy-core-v5.1.md) include
one unresolved finance case for compact. Owner retains merge and deployment.

Next command with the staged compact assets on the evaluation host

```sh
KAVACH_ASSIST_NER_DIR=/tmp/v5/small .venv/bin/python -m evaluation.assist_replay
```

## Privacy Core V5.2

12 December 2026 UTC. Runtime `261d178201b671e4f27cd2de0c39cee1926cf179`,
baseline `7f828ced14dcc22715db0bee6e4ee4e9db91beb0`. Workbench tree unchanged.
Python 3.12 passed 427 + 427 + 426 tests. MaskFlow, demo and disconnected
Qwen replay passed. [Verification and reproduction](../privacy-core-v5.2.md)
include the training, independent challenge, timing and simulated providers.
Live provider acceptance, sealed operator assessment and site verification
remain open. The owner handles merge and deployment.

Next command to inspect the outstanding compact challenge cases on the evaluation host

```sh
bash evaluation/disconnected.sh -m evaluation.independent_v52 --assets /tmp/v5/small
```

## Privacy Core V5.3

12 December 2026 UTC. Baseline `035aba82b0b0c3059dd0004b1f8f32b6920880f1`.
Runtime `ff19c63e4e76a7af4fe4c5bcde38ad80216df62d`. Workbench unchanged.
Python 3.12 passed 435 + 434 + 434 tests. MaskFlow and the local demo passed.
The [paired evaluation](../privacy-core-v5.3.md) records 500 development
documents, 500 reserved documents and 300 cross-dataset records. Live synthetic
OpenRouter probes passed on reviewed text and documents and a separate tool
route using a test-only HTTPS proxy. The nine-case replay still passes 8/9
with compact or GLiNER and 7/9 with rules. Independent sealed testing and
operator acceptance remain open. Owner controls merge and deployment.

Next command on the evaluation host to reproduce the remaining finance conflict

```sh
KAVACH_ASSIST_NER_DIR=/tmp/v5/small .venv/bin/python -m evaluation.assist_replay
```

## Privacy Core V6

12 December 2026 UTC. Runtime `28f2c35d536189403279a97af99f78c3ba530fef`.
Baseline `e5bcf76b2d035e5dae5d883856151bd64df94bd4`. Unchanged workbench.
Python 3.12 passed 456 tests per shard, 1,368 in total. The traced guard subset
passed 92 checks with no non-loopback attempts or unresolved destinations.
MaskFlow and the local demo passed. [Paired results](../privacy-core-v6.md)
cover 1,000 fresh English records, the local HTTP latency benchmark and
the synthetic live OpenRouter document probe. The 99% target remains open.
Independent site acceptance, merge and deployment remain with the owner.

Next command on the evaluation host to repeat the compact overhead check

```sh
bash evaluation/disconnected.sh -m evaluation.compact_latency /tmp/v5/small --pairs 300
```

## 2026-12-12 UTC · V6.2 compact English

Runtime `9e6e31331c21ddcd2f740abd4608f65c943733e1` against V6 `cd83723daa60c206c1782dc8004c298a874fcb4a`. [Paired results and limitations](../privacy-core-v6.2.md). The three shards passed 470, 470 and 469 tests with the prepared asset paths. MaskFlow smoke and standalone demo passed. The compact industry replay failed the finance case. The two live probes were synthetic only. No production merge or deployment.

```sh
export KAVACH_TEST_GLINER_DIR=/tmp/v5/gliner KAVACH_TEST_COMPACT_DIR=/tmp/v5/small KAVACH_TEST_NER_DIR=/tmp/kavach-ner KAVACH_NATIVE_LIB=/tmp/kavach-rust/libkavach_ascii.so KAVACH_TEST_HAPROXY_ROOT=/tmp/v3-proxy/verified KAVACH_TEST_CODEX_EXECUTABLE=/opt/codex/bin/codex
for i in 1 2 3; do .venv/bin/python -m pytest -q -rs -p evaluation.pytest_shards --kavach-test-shard "$i/3"; done
.venv/bin/python evaluation/maskflow_smoke.py
.venv/bin/python -m evaluation.demo
KAVACH_ASSIST_NER_DIR=/tmp/v5/small .venv/bin/python -m evaluation.assist_replay
bash evaluation/disconnected.sh -m evaluation.independent_v52 --assets /tmp/v5/small
bash evaluation/disconnected.sh -m evaluation.english_coverage /tmp/k62/page4.json --assets /tmp/v5/small
bash evaluation/disconnected.sh -m evaluation.english_coverage /tmp/k62/ai*.json --assets /tmp/v5/small
bash evaluation/disconnected.sh -m evaluation.compact_latency /tmp/v5/small --pairs 300
```

Gate-only follow-up `5a694956644eb2943258afeaffb19129758a101c` passed both tests with `.venv/bin/python -m pytest -q tests/test_v62_gate.py`. Next command from the unpacked source directory is `python -m evaluation.coverage_gate --pair ../evidence/base-nv.json ../evidence/new-nv.json --pair ../evidence/base-ai.json ../evidence/new-ai.json`. Expected exit 1. Resolve remaining misses and excess masking before reassessing on fresh records.

## 2026-12-12 UTC · V6.3 accuracy sprint

Tested runtime `b4da03caf36414f3251468c9d5fafcd5d8c0325e` against V6.2 `01e435b7eea6e5de81105946fbe8ecc252943f88`. Same six test asset variables as V6.2. Shards passed 483, 482 and 482 tests. MaskFlow smoke, standalone demo and nine industry cases passed. [Measured results and release blockers](../privacy-core-v6.3.md). No production merge, deployment or site acceptance.

```sh
for i in 1 2 3; do .venv/bin/python -m pytest -q -rs -p evaluation.pytest_shards --kavach-test-shard "$i/3"; done
.venv/bin/python evaluation/maskflow_smoke.py
.venv/bin/python -m evaluation.demo
KAVACH_ASSIST_NER_DIR=/tmp/v5/small .venv/bin/python -m evaluation.assist_replay
bash evaluation/disconnected.sh -m evaluation.independent_v52 --assets /tmp/v5/small
bash evaluation/disconnected.sh -m evaluation.credential_challenge --assets /tmp/v5/small
bash evaluation/disconnected.sh -m evaluation.credential_challenge --alternate --assets /tmp/v5/small
for p in /tmp/k63/release /tmp/k63/fresh; do
  bash evaluation/disconnected.sh -m evaluation.english_coverage "$p/page.json" --assets /tmp/v5/small
  bash evaluation/disconnected.sh -m evaluation.english_coverage "$p"/ai*.json --assets /tmp/v5/small
done
bash evaluation/disconnected.sh -m evaluation.compact_latency /tmp/v5/small --pairs 300
```

The evaluation-only update at `36c4ae96d2a7583e17e0f3a983143c8a5d60a10f` added the second public sample and credential-specific criteria. Its test passed with `.venv/bin/python -m pytest -q tests/test_v63_gate.py`. Next command from the unpacked source directory is `python -m evaluation.accuracy_sprint ../evidence`. Expected exit 1. Investigate contextual codes, passwords and partial cookie masking before another fresh evaluation.

## 2026-12-12 UTC · V7 release candidate

Compared V6.3 `31f3e7973f450f0aeb06db79edae29f4396860e1` with runtime `4de39ba5915437fa966759d3b28fcfa1cf966eeb`. The first V7 build `9f939166e70110a81964a184dc427dbbd9373303` passed 1,612 tests. Validation build `7557c4e2bf1613ca21b87474cf05b79a3d7fecfe` passed 1,662. The validation sample led to additional credential changes. Build `859c01879af100546a09f32b6859e06b67c7c8e5` passed 1,700 tests before the final review and echo fixes. The final sample stayed separate until the runtime was frozen. [V7 measurements, limits and decision](../privacy-core-v7.md).

Final focused tests **346 passed**. Final clean checkout **1,701 passed** across three shards of 567, with zero failures or skips. The smoke checks, local demo, nine industry scenarios, 38 workbench tests, production build, type checking and paired demo passed. The workbench build used the first V7 archive. Its tracked files were identical on the final runtime, which was used for the paired demo. The local CPU model passed in isolation after a failed concurrent attempt. Two live fictional OpenRouter requests passed on the final runtime. The English coverage and credential checks failed on the independent sample. The owner retains production merge, deployment and site acceptance.

The commands below used Python 3.12, Node 24 and the six asset paths from the [developer checks](../v7-checks.md). `KAVACH_LAB_PYTHON` identifies the Python environment on the evaluation host. Each public page contained 500 distinct English records. The baseline used the same latency harness copied into its temporary source archive.

```sh
export KAVACH_LAB_PYTHON=/workspace/kavach-pre-router/.venv/bin/python
export KAVACH_TEST_COMPACT_DIR=/tmp/v5/small KAVACH_TEST_GLINER_DIR=/tmp/v5/gliner
export KAVACH_TEST_NER_DIR=/tmp/kavach-ner KAVACH_NATIVE_LIB=/tmp/kavach-rust/libkavach_ascii.so
export KAVACH_TEST_HAPROXY_ROOT=/tmp/v3-proxy/verified KAVACH_TEST_CODEX_EXECUTABLE=/opt/codex/bin/codex
"$KAVACH_LAB_PYTHON" -m evaluation.check_v7 --smoke
"$KAVACH_LAB_PYTHON" -m evaluation.check_v7
"$KAVACH_LAB_PYTHON" evaluation/maskflow_smoke.py
"$KAVACH_LAB_PYTHON" -m evaluation.demo
KAVACH_ASSIST_NER_DIR=/tmp/v5/small "$KAVACH_LAB_PYTHON" -m evaluation.assist_replay
"$KAVACH_LAB_PYTHON" -m evaluation.qualification.review_smoke --output /tmp/k7/release/review.json
"$KAVACH_LAB_PYTHON" -m evaluation.qualification.routing --output /tmp/k7/release/routing.json
(cd workbench && npm ci --offline && npm test && npm run typecheck && NEXT_TELEMETRY_DISABLED=1 npm run build)
"$KAVACH_LAB_PYTHON" -m evaluation.demo --workbench /tmp/k7/next/workbench
bash evaluation/disconnected.sh -m evaluation.independent_v52 --assets /tmp/v5/small
bash evaluation/disconnected.sh -m evaluation.credential_challenge --assets /tmp/v5/small
bash evaluation/disconnected.sh -m evaluation.credential_challenge --alternate --assets /tmp/v5/small
bash evaluation/disconnected.sh -m evaluation.credential_challenge --v7 --assets /tmp/v5/small
bash evaluation/disconnected.sh -m evaluation.changed_reply --assets /tmp/v5/small
for page in /tmp/k7blind/{,fresh-}{ai,nv}.json /tmp/k7{confirm,lock}/{ai,nv}.json; do
  bash evaluation/disconnected.sh -m evaluation.english_coverage "$page" --assets /tmp/v5/small
done
bash evaluation/disconnected.sh -m evaluation.compact_latency /tmp/v5/small --pairs 300
bash evaluation/disconnected.sh -m evaluation.compact_latency /tmp/v5/small --pairs 100 --changed
bash evaluation/disconnected.sh -m evaluation.compact_latency /tmp/v5/small --pairs 25 --cli
```

Next command from the extracted `kavach` directory is `python -m evaluation.accuracy_sprint --v7 ../evidence`. Expected exit 1 until all criteria pass. Keep the raw pages, approval credentials and model assets outside source control.

## V8 evaluation candidate · 2026-12-14 UTC

[Plan](plans/2026-12-14-kavach-v8.md) · [Methods, evidence and reproduction](../privacy-core-v8.md)

The clean V7.1 baseline was `7ad8689025bb1683bd34f81510c44c1796b3faa5` (1,755 passing). The verified V8 runtime was `bd10a03450bef5263db1da22154b2192f871ccf7` (2,022 passing over the three CI shards, zero failed or skipped). Node 24.22.3 passed 38 tests, type checking and the production workbench build. The local model and CLI, masked MCP and pipe, review, routing, MaskFlow, deterministic arithmetic, and a separately signed qualification archive were exercised on this runtime. A temporary test key covered the archive. No production signing or approval occurred.

On the final 2,000 new English texts the hybrid profile provided 1,950 previews, with complete coverage in 1,690 and exact echo restoration in all 1,950. Of 398 credential labels, six were incompletely protected. None of the six paired comparisons met the full release criteria. All comparisons retain the original per-page thresholds. The historical V7 equal-denominator check also rejects changes to processed row counts. The configured field check returned 95 of 96 exact replies on both neural profiles. The independent sealed set, actual cloud and site acceptance remain open. Keep free-form requests under review. The owner controls merge and deployment.

Next command on the prepared evaluation host from a clean Git checkout follows. The emitted report records the checked commit. The separate source-and-evidence export includes `evidence/regression.json`, `evidence/head-regression.json` and `evidence/pairs/`. From its extracted `kavach` directory, run `python ../evidence/tools/check_reports.py` to verify the paired counts.

```sh
KAVACH_TEST_COMPACT_DIR=/tmp/v5/small KAVACH_TEST_GLINER_DIR=/tmp/v5/gliner \
KAVACH_TEST_NER_DIR=/tmp/kavach-ner KAVACH_NATIVE_LIB=/tmp/kavach-rust/libkavach_ascii.so \
KAVACH_TEST_HAPROXY_ROOT=/tmp/v3-proxy/verified KAVACH_TEST_CODEX_EXECUTABLE=/opt/codex/bin/codex \
.venv/bin/python -m evaluation.check_v7
```
