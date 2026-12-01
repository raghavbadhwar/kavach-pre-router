#!/usr/bin/env bash
# Collect the V4 scorecard inputs from the released, immutable run directories.
set -euo pipefail

if (( $# != 2 )) || [[ $1 != public && $1 != final ]]; then
  printf '%s\n' 'Usage: assemble-v4.sh public|final NEW_OPERATIONAL_EVIDENCE_JSON' >&2
  exit 2
fi

v4_output=$(realpath -m -- "$2")
v4_repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$v4_repo"
v4_python=${KAVACH_V4_PYTHON:-/workspace/scratch/kavach-qualification-v4.EB90EYWc/venv/bin/python}
v4_checkout=${KAVACH_V4_CHECKOUT:-/workspace/kavach-qualification-v4}
v4_baseline=${KAVACH_V4_BASELINE:-/workspace/kavach-qualification-baseline}
v4_workbench=${KAVACH_V4_WORKBENCH:-/workspace/kavach-workbench}
v4_replay=${KAVACH_V4_PUBLIC_REPLAY:-/workspace/scratch/kavach-qual-integration/public-v4}
v4_runtime=${KAVACH_V4_RUNTIME_DELIVERY:-/workspace/shared/kavach-qualification/v4-9a8e1af}
v4_soak=${KAVACH_V4_SOAK:-/workspace/scratch/kavach-v4-native-formal1800}
# Independently recorded in the operator guide. The delivered key does not supply this pin.
v4_key_sha=3f8a39bb0b3dd22965464f277aee87f2e48193206d3862e0f92003bf4505deff

v4_args=(--checkout "$v4_checkout" --workbench "$v4_workbench" --replay "$v4_replay"
  --runtime-delivery "$v4_runtime" --public-key-sha256 "$v4_key_sha"
  --soak "$v4_soak" --soak-namespace "$v4_soak.namespace.log"
  --soak-native "$v4_soak.runtime.json" --soak-live-workers "$v4_soak.live-runtime.txt"
  --output "$v4_output")
if [[ $1 == final ]]; then
  v4_released=${KAVACH_V4_RELEASED_HOLDOUT:?Set the released holdout path after custodian handoff}
  v4_candidate_capture=${KAVACH_V4_CANDIDATE_CAPTURE:?Set the released candidate capture path}
  v4_baseline_capture=${KAVACH_V4_BASELINE_CAPTURE:?Set the released real baseline capture path}
  v4_candidate_grade=${KAVACH_V4_CANDIDATE_GRADE:?Set the reproduced pre-operations grade path}
  v4_args+=(--holdout "$v4_released" --holdout-version v4 --candidate-capture "$v4_candidate_capture"
    --baseline-capture "$v4_baseline_capture" --baseline-checkout "$v4_baseline"
    --run-settings evaluation/qualification/scorecard-v4-run-settings.json --grade "$v4_candidate_grade")
  if [[ -n ${KAVACH_V4_JUDGMENTS:-} ]]; then
    v4_args+=(--judgments "$KAVACH_V4_JUDGMENTS")
  fi
  if [[ -n ${KAVACH_V4_METADATA_COUNTERFACTUALS:-} ]]; then
    v4_args+=(--metadata-counterfactuals "$KAVACH_V4_METADATA_COUNTERFACTUALS")
  fi
  if [[ -n ${KAVACH_V4_INDEPENDENT_REVIEW:-} ]]; then
    v4_args+=(--independent-review "$KAVACH_V4_INDEPENDENT_REVIEW")
  fi
fi
exec "$v4_python" -m evaluation.qualification.operational_evidence "${v4_args[@]}"
