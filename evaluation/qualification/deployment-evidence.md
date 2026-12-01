# Selected gateway deployment evidence

V5 evaluation can use the same gateway entrypoint for its captured requests, public replay, offline lifecycle, and paired socket soak. Create the description from the clean candidate checkout after selecting the measured deployment. Preserve its checksum independently with the predeclared run settings. The description binds the application source, entrypoint, number of gateway processes per instance, blocking workers, and one 16-request admission limit. It does not contain credentials or provider addresses.

```sh
python -m evaluation.qualification.deployment describe \
  --source "$V5_GATEWAY" --launcher native --gateway-workers 4 --blocking-workers 1 \
  --output "$DEPLOYMENT"
sha256sum "$DEPLOYMENT"
```

Choose `--launcher leastconn` only if its independent comparison selected that release mode. Add the already verified private `--proxy-root`, `--proxy-kit-manifest "$KIT/SHA256SUMS"`, and one `--proxy-file` argument for each canonical runtime file from the pinned distribution. The evaluator checks the three operative ELF files and the complete pinned Debian operator-kit inventory. The signed archive must include the inventory and all entries under `components/haproxy/`, including the binary packages, corresponding source and notices. The operator unpacks the three verified binary packages with `dpkg-deb -x` into a private directory and passes that location as the proxy root. Both entrypoints accept the existing gateway keys, state, policy, provider and model variables. Ports remain local to the caller and its isolated namespace.

```sh
python -m evaluation.qualification.release_replay --gateway "$V5_GATEWAY" \
  --baseline "$BASELINE_CHECKOUT" --workbench "$WORKBENCH" \
  --assets "$MODEL_ASSETS" --output "$PUBLIC_REPLAY" \
  --deployment-file "$DEPLOYMENT" --deployment-sha256 "$DEPLOYMENT_SHA"

evaluation/disconnected.sh -m evaluation.qualification.load \
  --seconds 1800 --output "$SOAK" --deployment-file "$DEPLOYMENT" --deployment-sha256 "$DEPLOYMENT_SHA"

python -m evaluation.qualification.verify_load "$SOAK" --checkout "$V5_GATEWAY" \
  --deployment-file "$DEPLOYMENT" --deployment-sha256 "$DEPLOYMENT_SHA"
```

The same flags apply to `holdout_run` and the candidate's `score` invocation for V5 and V6. Give `score` the frozen `--gateway-source` and its selected deployment. These releases launch one complete configured gateway instance per evaluator lane, each with its own exact wire recorder. The evaluator records every observed worker PID. The paired load exercises one full shared instance with the original 16-client workload. The historical baseline uses its exact single-process application in a separate lane for each recorder. Record both gateway layouts, model thread and slot counts, and both provider deadlines in predeclared settings, together with `candidate_deployment_sha256`. The pinned corpus digest selects these requirements even when the caller omits the version flag.

Each signed deployment-bound archive carries `assets/deployment.json`. Supply its separately recorded `KAVACH_EVALUATION_DEPLOYMENT_SHA256` to `offline-lifecycle.sh`, and set `KAVACH_EVALUATION_PROXY_ROOT` only for a selected, verified proxy extraction. The lifecycle verifies the archive and launches its own extracted description. Its `deployment-observed.json` hashes the resulting phase files and must be included in the published evidence checksum inventory. The operational assembler accepts the same deployment flags and independently checks the signed description, observed lifecycle, public replay, soak and candidate capture. V5 and V6 use `--run-settings FILE --run-settings-sha256 SHA` for predeclared settings.

V6 uses the original scorecard thresholds and the separately registered 300-document commitment. The custodian retains the held corpus and supplemental source counterfactuals. Keep any supplemental replay outside the 600-task score denominator. [V6 commitment](holdout_commitment-v6.json) · [Frozen scorecard](scorecard.md) · [Resumable evidence commands](replay-qualification.md)

## Integrated synthetic smoke

Evaluator integration commit `5612ebb0ec60d9dda6c45f6b196701af851866cb` passed 21 focused tests. A disconnected, one-second run exercised the pinned HAProxy front door and four actual gateway workers. Its 32 matched pairs passed the load verifier, the 17th request received HTTP 429 and readiness stayed HTTP 200. The local outage had one provider attempt and zero simulated external attempts. The raw pairs SHA-256 was `2afd9730d68832f3b06ff9b6d973bc0846f661e127fa9d105f418ede2c3699d4`. This duration provides functional evidence.

Two synthetic requests exercised two simultaneous complete gateway instances with four workers each. Each instance used an independent recorder and recovered its own case's exactly projected payment. Both provider requests omitted the seeded private annotation. The workspace smoke command and observed files are `/workspace/scratch/kavach-v5-evaluator-smoke.sh` and `/workspace/scratch/kavach-v5-evaluator-topology-smoke`.
