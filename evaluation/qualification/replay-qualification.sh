#!/usr/bin/env bash
# Run one resumable evidence stage. Blind capture stays with the custodian.
set -euo pipefail
umask 077

if (( $# != 2 )) || [[ ! $1 =~ ^(witness|grade|baseline-grade|assemble|score)$ ]]; then
  printf '%s\n' 'Usage: replay-qualification.sh witness|grade|baseline-grade|assemble|score EXISTING_OUTPUT_DIR' >&2
  exit 2
fi

phase=$1
out=$(realpath -e -- "$2")
[[ -d $out ]]
evaluator=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
python=${KAVACH_Q_PYTHON:?Set the absolute path to the prepared evaluator Python}
[[ $python == /* && -x $python ]]
version=${KAVACH_Q_VERSION:-v6}
case "$version" in v5|v6) ;; *) exit 2 ;; esac

exec 9>"$out/.qualification-stage.lock"
flock -n 9 || { printf '%s\n' 'A stage already owns this output directory.' >&2; exit 1; }
cd "$evaluator"

if [[ $phase == witness ]]; then
  runtime=$(realpath -e -- "${KAVACH_Q_RUNTIME:?Set the verified signed runtime stage}")
  public_key=$(realpath -e -- "${KAVACH_Q_PUBLIC_KEY:?Set the independently trusted public key file}")
  public_key_sha=${KAVACH_Q_PUBLIC_KEY_SHA256:?Set the independently trusted public key SHA-256}
  deploy_sha=${KAVACH_Q_DEPLOYMENT_SHA256:?Set the selected deployment SHA-256}
  source="$runtime/extracted/source"
  deploy="$runtime/extracted/assets/deployment.json"
  destination="$out/metadata-witness"
  [[ ! -e $destination ]]
  staging=$(mktemp -d -- "$out/.metadata-witness.XXXXXXXX")
  trap 'if [[ -d $staging ]]; then printf "Witness diagnostics retained at %s\n" "$staging" >&2; fi' EXIT

  "$python" -B -m evaluation.qualification.metadata_witness verify "$runtime" "$public_key" \
    "$public_key_sha" "$deploy_sha" > "$staging/signed-tree.json"
  if [[ -d $runtime/proxy-root ]]; then
    export KAVACH_EVALUATION_PROXY_ROOT="$runtime/proxy-root"
  else
    unset KAVACH_EVALUATION_PROXY_ROOT
  fi
  export KAVACH_EVALUATION_DEPLOYMENT="$deploy" KAVACH_EVALUATION_DEPLOYMENT_SHA256="$deploy_sha"
  KAVACH_LAB_PYTHON="$runtime/venv/bin/python" "$source/evaluation/disconnected.sh" \
    -m evaluation.qualification.egress --phase metadata-counterfactuals --output "$staging/egress.json" -- \
    -B -m evaluation.qualification.paired_fields --output "$staging/raw.json" \
    > "$staging/command.log" 2> "$staging/namespace.log"
  "$python" -B -m evaluation.qualification.metadata_witness bind "$runtime" "$deploy_sha" \
    "$staging/raw.json" "$staging/egress.json" "$staging/paired-fields.json"
  mv -T -- "$staging" "$destination"
  printf '%s\n' "$destination/paired-fields.json"
  exit 0
fi

inputs=$(realpath -e -- "${KAVACH_Q_INPUTS:?Set the scored-inputs directory approved by the custodian}")
candidate=$(realpath -e -- "${KAVACH_Q_CANDIDATE:?Set the exact frozen candidate git checkout}")
cases="$inputs/holdout-released.json"
candidate_capture="$inputs/candidate-capture.json"
baseline_capture="$inputs/baseline-real-capture.json"

deployment=(--deployment-file "${KAVACH_Q_DEPLOYMENT:?Set the verified deployment description}"
  --deployment-sha256 "${KAVACH_Q_DEPLOYMENT_SHA256:?Set its independently recorded SHA-256}")
if [[ -n ${KAVACH_Q_PROXY_ROOT:-} ]]; then
  deployment+=(--proxy-root "$KAVACH_Q_PROXY_ROOT")
fi
metadata=(--metadata-counterfactuals "${KAVACH_Q_METADATA:-$out/metadata-witness/paired-fields.json}")
if [[ -n ${KAVACH_Q_JUDGMENTS:-} ]]; then
  metadata+=(--judgments "$KAVACH_Q_JUDGMENTS")
fi

temporary=$(mktemp -- "$out/.qualification-${phase}.XXXXXXXX")
trap 'rm -f -- "$temporary"' EXIT
candidate_score=(--holdout-version "$version" --cases "$cases" --replay "$candidate_capture"
  --gateway-source "$candidate" "${deployment[@]}" "${metadata[@]}")

case "$phase" in
  grade|score)
    target="$out/candidate-grade.json"
    if [[ $phase == score ]]; then
      target="$out/score-report.json"
      candidate_score+=(--operational-evidence "$out/operational-evidence.json")
    fi
    [[ ! -e $target ]]
    "$python" -B -m evaluation.qualification.score "${candidate_score[@]}" --output "$temporary"
    ;;
  baseline-grade)
    target="$out/baseline-clean-grade.json"
    [[ ! -e $target ]]
    "$python" -B -m evaluation.qualification.score --holdout-version "$version" --cases "$cases" \
      --replay "$baseline_capture" --gateway-source "${KAVACH_Q_BASELINE:?Set the exact historical git checkout}" \
      --output "$temporary"
    ;;
  assemble)
    target="$out/operational-evidence.json"
    [[ ! -e $target ]]
    # The assembler requires a new output file.
    rm -f -- "$temporary"
    soak=${KAVACH_Q_SOAK:?Set the independently verified formal soak directory}
    review=()
    if [[ -n ${KAVACH_Q_INDEPENDENT_REVIEW:-} ]]; then
      review=(--independent-review "$KAVACH_Q_INDEPENDENT_REVIEW")
    fi
    "$python" -B -m evaluation.qualification.operational_evidence \
      --checkout "$candidate" --workbench "${KAVACH_Q_WORKBENCH:?Set the frozen workbench checkout}" \
      --replay "${KAVACH_Q_PUBLIC_REPLAY:?Set the verified public replay directory}" \
      --runtime-delivery "${KAVACH_Q_RUNTIME_DELIVERY:?Set the verified published runtime delivery}" \
      --public-key-sha256 "${KAVACH_Q_PUBLIC_KEY_SHA256:?Set the independently trusted public key SHA-256}" \
      --soak "$soak" --soak-namespace "${KAVACH_Q_SOAK_NAMESPACE:-$soak.namespace.log}" \
      --soak-native "${KAVACH_Q_SOAK_NATIVE:-$soak.runtime.json}" \
      --soak-live-workers "${KAVACH_Q_SOAK_LIVE_WORKERS:-$soak.live-runtime.txt}" \
      --holdout-version "$version" --holdout "$cases" --candidate-capture "$candidate_capture" \
      --baseline-capture "$baseline_capture" --baseline-checkout "${KAVACH_Q_BASELINE:?Set the exact historical git checkout}" \
      --grade "$out/candidate-grade.json" --run-settings "${KAVACH_Q_SETTINGS:?Set the preregistered run settings}" \
      --run-settings-sha256 "${KAVACH_Q_SETTINGS_SHA256:?Set the registered run settings SHA-256}" \
      "${deployment[@]}" "${metadata[@]}" "${review[@]}" --output "$temporary"
    ;;
esac

# Link atomically so an existing receipt cannot be overwritten on resume.
ln -T -- "$temporary" "$target"
printf '%s\n' "$target"
