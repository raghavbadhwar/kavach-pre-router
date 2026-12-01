#!/usr/bin/env bash
# Verify the transfer archive before running any code from it.
set -euo pipefail
umask 077

if (( $# != 4 )); then
  printf '%s\n' 'Usage: offline-lifecycle.sh ARCHIVE PUBLIC_KEY PUBLIC_KEY_SHA256 NEW_STAGE' >&2
  exit 2
fi

qualification_archive=$(realpath -e -- "$1")
qualification_public_key=$(realpath -e -- "$2")
qualification_fingerprint=$3
qualification_stage=$(realpath -m -- "$4")
qualification_repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
qualification_python=${KAVACH_LAB_PYTHON:-$(command -v python3.12)}

mkdir -- "$qualification_stage"
cp --reflink=auto -- "$qualification_archive" "$qualification_stage/kavach-qualification-linux-x86_64-cp312.tar.gz"
cd "$qualification_repo"
"$qualification_python" -m evaluation.qualification.pack verify \
  --archive "$qualification_stage/kavach-qualification-linux-x86_64-cp312.tar.gz" \
  --public-key "$qualification_public_key" --public-key-sha256 "$qualification_fingerprint" \
  --extract "$qualification_stage/extracted" > "$qualification_stage/verify.json"
openssl pkeyutl -verify -rawin -pubin -inkey "$qualification_public_key" \
  -in "$qualification_stage/extracted/manifest.json" -sigfile "$qualification_stage/extracted/manifest.sig" \
  > "$qualification_stage/openssl-verification.txt"

qualification_deployment="$qualification_stage/extracted/assets/deployment.json"
if [[ -f $qualification_deployment ]]; then
  : "${KAVACH_EVALUATION_DEPLOYMENT_SHA256:?Provide the independently pinned deployment SHA-256}"
  qualification_actual_deployment=$(sha256sum -- "$qualification_deployment")
  if [[ ${qualification_actual_deployment%% *} != "$KAVACH_EVALUATION_DEPLOYMENT_SHA256" ]]; then
    printf '%s\n' "The installed archive and frozen deployment descriptions differ." >&2
    exit 2
  fi
  export KAVACH_EVALUATION_DEPLOYMENT="$qualification_deployment"
  if [[ -d $qualification_stage/extracted/components/haproxy && -z ${KAVACH_EVALUATION_PROXY_ROOT:-} ]]; then
    KAVACH_LAB_PYTHON="$qualification_python" evaluation/disconnected.sh \
      -m evaluation.qualification.egress --phase proxy-private-extraction \
      --output "$qualification_stage/proxy-extraction-egress.json" -- \
      -m evaluation.qualification.pack extract-proxy --bundle "$qualification_stage/extracted" \
      --public-key "$qualification_public_key" --public-key-sha256 "$qualification_fingerprint" \
      --deployment-sha256 "$KAVACH_EVALUATION_DEPLOYMENT_SHA256" \
      --output "$qualification_stage/proxy-root" > "$qualification_stage/proxy-extracted.json"
    export KAVACH_EVALUATION_PROXY_ROOT="$qualification_stage/proxy-root"
  fi
  "$qualification_python" -m evaluation.qualification.deployment verify-packaged --stage "$qualification_stage"
elif [[ -n ${KAVACH_EVALUATION_DEPLOYMENT:-}${KAVACH_EVALUATION_DEPLOYMENT_SHA256:-}${KAVACH_EVALUATION_PROXY_ROOT:-} ]]; then
  printf '%s\n' "The signed archive does not contain the selected deployment." >&2
  exit 2
fi

cd "$qualification_stage/extracted/source"
export KAVACH_LAB_PYTHON=$qualification_python
evaluation/disconnected.sh -m evaluation.qualification.egress \
  --phase signed-clean-install --output "$qualification_stage/install-egress.json" -- \
  -m evaluation.qualification.offline install --bundle "$qualification_stage/extracted" \
  --venv "$qualification_stage/venv" --public-key "$qualification_public_key" \
  --public-key-sha256 "$qualification_fingerprint" > "$qualification_stage/install.log"

export KAVACH_LAB_PYTHON="$qualification_stage/venv/bin/python"
evaluation/disconnected.sh -m evaluation.qualification.egress \
  --phase fixture-runtime --output "$qualification_stage/fixture-egress.json" -- \
  -m evaluation.demo > "$qualification_stage/fixture-observed.json"
evaluation/disconnected.sh -m evaluation.qualification.egress \
  --phase real-runtime-review --output "$qualification_stage/review-egress.json" -- \
  -m evaluation.qualification.review_smoke --assets "$qualification_stage/extracted/assets" \
  --output "$qualification_stage/review-observed.json"
evaluation/disconnected.sh -m evaluation.qualification.egress \
  --phase paired-operator-recovery --output "$qualification_stage/recovery-egress.json" -- \
  -m pytest -q -p no:cacheprovider \
  tests/test_high_assurance.py::test_old_review_snapshot_cannot_repeat_after_storage_rotation \
  tests/test_qualification_vault.py::test_recovery_operator_preserves_bindings_and_live_revocation \
  tests/test_qualification_vault.py::test_recovery_rolls_back_a_killed_rotation_process \
  tests/test_restored_tenants.py tests/test_restored_expiry.py \
  tests/test_recovery_integrity.py > "$qualification_stage/recovery-test.txt"
evaluation/disconnected.sh -m evaluation.qualification.egress \
  --phase historical-migration-and-rollback --output "$qualification_stage/upgrade-egress.json" -- \
  -m evaluation.qualification.upgrade --baseline "$qualification_stage/extracted/baseline" \
  --output "$qualification_stage/upgrade-observed.json"

if [[ -f $qualification_deployment ]]; then
  "$KAVACH_LAB_PYTHON" -m evaluation.qualification.deployment record-lifecycle --stage "$qualification_stage" \
    > "$qualification_stage/deployment-observed.json"
fi

printf 'Verified archive and lifecycle observations in %s\n' "$qualification_stage"
