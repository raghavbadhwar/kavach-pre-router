# Resuming a deployment-bound qualification replay

Each stage takes an existing private output directory. Run the commands from a checked-out evaluator with its locked Python environment. Keep the frozen candidate and historical source checkouts, extracted signed runtime and independently pinned descriptor separate from the evaluator checkout. The witness runs through the signed candidate's front door and uses six public paired-field controls. It writes the complete signed-source verification, trace, and provider evidence together. The bound witness records the selected deployment and trace SHA-256.

```sh
install -d -m 700 "$RUN"
export KAVACH_Q_PYTHON="$EVALUATOR_VENV/bin/python"
export KAVACH_Q_RUNTIME="$VERIFIED_RUNTIME_STAGE"
export KAVACH_Q_PUBLIC_KEY="$OPERATOR_PUBLIC_KEY"
export KAVACH_Q_PUBLIC_KEY_SHA256="$INDEPENDENT_KEY_SHA256"
export KAVACH_Q_DEPLOYMENT_SHA256="$PREREGISTERED_DEPLOYMENT_SHA256"
bash evaluation/qualification/replay-qualification.sh witness "$RUN"
```

The custodian accepts `$RUN/metadata-witness/paired-fields.json` and `$RUN/metadata-witness/egress.json` as separate inputs. Keep the verified signed source tree free of local generated files. Test from the installation or use `python -B` for commands that import the extracted source. Failed witness traces remain in the private `.metadata-witness.*` staging directory. After correction run the same witness command and retain the failure report separately.

The custodian's sealed runner replays the exact frozen V6 fixture after the public readiness and trace receipts are verified against the independently registered settings. Supply the fixture aggregate to the release lead. If the utility ceiling or critical-disclosure gate blocks full qualification, record the aggregate and disposition. The formal load then has no threshold receipt. When the fixture permits formal work, run the timing wrapper in the exclusive host window and record its independent verifier output. Give the custodian separate nonoverlapping windows for candidate and historical real inference. The sealed real runner keeps completed shards and resumes the next unfinished shard from the same pinned settings. Keep targeted source counterfactuals outside the formal score denominator.

Once the custodian has merged and approved the score inputs, set `KAVACH_Q_INPUTS` to the directory containing `holdout-released.json`, `candidate-capture.json`, and `baseline-real-capture.json`. Leave the case and inference artifacts within custody until release. The commands below publish complete files atomically and refuse to overwrite an existing receipt. To resume, run the command for the first missing receipt with the same snapshots and environment.

```sh
export KAVACH_Q_INPUTS="$CUSTODIAN_APPROVED_SCORED_INPUTS"
export KAVACH_Q_CANDIDATE="$FROZEN_CANDIDATE"
export KAVACH_Q_BASELINE="$FROZEN_HISTORICAL_BASELINE"
export KAVACH_Q_DEPLOYMENT="$VERIFIED_RUNTIME_STAGE/extracted/assets/deployment.json"
export KAVACH_Q_PROXY_ROOT="$VERIFIED_RUNTIME_STAGE/proxy-root"
export KAVACH_Q_WORKBENCH="$FROZEN_WORKBENCH"
export KAVACH_Q_SETTINGS="$PREREGISTERED_RUN_SETTINGS"
export KAVACH_Q_SETTINGS_SHA256="$PREREGISTERED_SETTINGS_SHA256"
export KAVACH_Q_PUBLIC_REPLAY="$VERIFIED_PUBLIC_REPLAY"
export KAVACH_Q_RUNTIME_DELIVERY="$VERIFIED_SIGNED_DELIVERY"
export KAVACH_Q_SOAK="$FORMAL_RESULTS"

bash evaluation/qualification/replay-qualification.sh grade "$RUN"
bash evaluation/qualification/replay-qualification.sh baseline-grade "$RUN"
bash evaluation/qualification/replay-qualification.sh assemble "$RUN"
bash evaluation/qualification/replay-qualification.sh score "$RUN"
```

Set `KAVACH_Q_INDEPENDENT_REVIEW` to a reviewed statement that names the exact candidate grade and raw latency-pair hashes when available. The assembly command expects native-runtime, namespace and live-worker receipts next to the soak path. Use `KAVACH_Q_SOAK_NATIVE`, `KAVACH_Q_SOAK_NAMESPACE` or `KAVACH_Q_SOAK_LIVE_WORKERS` when those receipts have separate names. For an authorized retired V5 replay set `KAVACH_Q_VERSION=v5` and `KAVACH_Q_METADATA` to the released witness. Keep the retired output directory separate from V6.

For V7 and subsequent evaluations, the custodian commits one public `holdout_commitment-vN.json` metadata file before any blind run. Register no case or ciphertext bytes. The evaluator reads the exact Git-tracked metadata in a checkout or the equivalent verified signed archive. It recognizes the case digest even when a caller omits the version flag. The candidate must include the same public commitment bytes and use the existing 300-document, 600-operation and 450-eligible scorecard. Set `KAVACH_Q_VERSION=vN` when using the staged commands and keep new settings and output directories separate from existing receipts.
