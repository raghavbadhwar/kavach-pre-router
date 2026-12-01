#!/usr/bin/env bash
# Build and verify a frozen transfer, then install wheels without network access.
set -euo pipefail
umask 077

if (( $# != 10 && $# != 12 )); then
  printf '%s\n' 'Usage: stage-v5.sh CHECKOUT COMMIT DEPLOYMENT DEPLOYMENT_SHA256 MODEL_ASSETS WHEELHOUSE PRIVATE_KEY PUBLIC_KEY TRUST_SHA256 NEW_STAGE [PROXY_KIT PROXY_ROOT]' >&2
  exit 2
fi

checkout=$(realpath -e -- "$1")
frozen_commit=$2
selection=$(realpath -e -- "$3")
selection_sha=$4
model_assets=$(realpath -e -- "$5")
wheelhouse=$(realpath -e -- "$6")
private_key=$(realpath -e -- "$7")
public_key=$(realpath -e -- "$8")
trust_sha=$9
stage=$(realpath -m -- "${10}")
python=${KAVACH_LAB_PYTHON:-$(command -v python3.12)}
archive="$stage/kavach-qualification-linux-x86_64-cp312.tar.gz"

proxy_options=()
if (( $# == 12 )); then
  proxy_options=(--proxy-kit "$(realpath -e -- "${11}")" --proxy-root "$(realpath -e -- "${12}")")
fi
if [[ $(git -C "$checkout" rev-parse HEAD) != "$frozen_commit" || -n $(git -C "$checkout" status --porcelain) ]]; then
  printf '%s\n' 'Expected the clean, exact frozen checkout.' >&2
  exit 2
fi
if [[ $(openssl pkey -pubin -in "$public_key" -outform DER | sha256sum | cut -d ' ' -f 1) != "$trust_sha" ]]; then
  printf '%s\n' 'The public key does not match the independently trusted fingerprint.' >&2
  exit 2
fi

mkdir -m 700 -- "$stage"
cd "$checkout"
"$python" -m evaluation.qualification.pack build --repo "$checkout" --revision "$frozen_commit" \
  --asset-dir "$model_assets" --wheelhouse "$wheelhouse" --private-key "$private_key" \
  --public-key "$public_key" --archive "$archive" --deployment-file "$selection" \
  --deployment-sha256 "$selection_sha" "${proxy_options[@]}" > "$stage/build.json"
(cd "$stage" && sha256sum -- "${archive##*/}") > "$archive.sha256"
"$python" -m evaluation.qualification.pack verify --archive "$archive" --public-key "$public_key" \
  --public-key-sha256 "$trust_sha" --extract "$stage/extracted" > "$stage/verify.json"
openssl pkeyutl -verify -rawin -pubin -inkey "$public_key" -in "$stage/extracted/manifest.json" \
  -sigfile "$stage/extracted/manifest.sig" > "$stage/openssl-verification.txt"

export KAVACH_LAB_PYTHON="$python"
export KAVACH_EVALUATION_DEPLOYMENT="$stage/extracted/assets/deployment.json"
export KAVACH_EVALUATION_DEPLOYMENT_SHA256="$selection_sha"
unset KAVACH_EVALUATION_PROXY_ROOT
if (( ${#proxy_options[@]} )); then
  evaluation/disconnected.sh -m evaluation.qualification.egress --phase proxy-private-extraction \
    --output "$stage/proxy-extraction-egress.json" -- -m evaluation.qualification.pack extract-proxy \
    --bundle "$stage/extracted" --public-key "$public_key" --public-key-sha256 "$trust_sha" \
    --deployment-sha256 "$selection_sha" --output "$stage/proxy-root" > "$stage/proxy-extracted.json"
  export KAVACH_EVALUATION_PROXY_ROOT="$stage/proxy-root"
fi
"$python" -m evaluation.qualification.deployment verify-packaged --stage "$stage"
cd "$stage/extracted/source"
evaluation/disconnected.sh -m evaluation.qualification.egress --phase signed-clean-install \
  --output "$stage/install-egress.json" -- -m evaluation.qualification.offline install \
  --bundle "$stage/extracted" --venv "$stage/venv" --public-key "$public_key" \
  --public-key-sha256 "$trust_sha" > "$stage/install.log"
printf 'Verified and installed the selected deployment in %s\n' "$stage"
