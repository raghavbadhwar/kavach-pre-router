# Transfer the selected V5 deployment

The signed deployment description binds the frozen candidate commit, launcher bytes, worker and admission settings, and any required native artifacts. Record its SHA-256 in the accepted run settings before launching the measured runs. Use the same description for the signed transfer, paired load, blind capture and offline lifecycle. [Describe the selected deployment](deployment-evidence.md)

## Build and stage the transfer

From a trusted checkout, set the expected commit and independently recorded deployment and signer fingerprints. The model directory and wheelhouse contain the already staged public artifacts. Pass the key files by path and store the private key separately from the checkout and stage.

```sh
evaluation/qualification/stage-v5.sh "$CHECKOUT" "$COMMIT" "$DEPLOYMENT" "$DEPLOYMENT_SHA256" \
  "$MODEL_ASSETS" "$WHEELHOUSE" "$PRIVATE_KEY" "$PUBLIC_KEY" "$TRUST_SHA256" "$NEW_STAGE"
```

For the selected least-connections deployment, append two arguments. `PROXY_KIT` is the authenticated Debian kit containing `SHA256SUMS`; `PROXY_ROOT` is its separately verified private extraction used to bind the executable and libraries while building. The transfer contains the pinned package bytes, corresponding Debian sources, full notices and license texts, architecture and ABI evidence, and the authenticated Debian indexes. It also contains the source-controlled gateway and supervisor, the historical gateway, model and locked wheels. The builder accepts only the exact approved kit inventory.

The stage script validates the archive and independent trust root, extracts to a new directory, performs an independent OpenSSL signature check, and runs a traced, no-index, hash-required installation in a new venv. A proxy stage also extracts the signed package members into `proxy-root/` and verifies the executable and libraries selected by the description. It leaves `build.json`, `verify.json`, `openssl-verification.txt`, `install.log` and `install-egress.json` in the stage for inspection. The selected deployment can then run from that stage's interpreter and verified assets. The stage script stops after install.

## Verify and exercise the offline transfer

Run from a trusted checkout containing the V5 verifier. Use files relative to the received transfer directory and a fresh local output path. Confirm the signer fingerprint and deployment SHA through the release record separately from the archive.

```sh
sha256sum -c kavach-qualification-linux-x86_64-cp312.tar.gz.sha256
export KAVACH_EVALUATION_DEPLOYMENT_SHA256="$DEPLOYMENT_SHA256"
/path/to/trusted-checkout/evaluation/qualification/offline-lifecycle.sh \
  ./kavach-qualification-linux-x86_64-cp312.tar.gz ./kavach-qualification-public.pem \
  "$TRUST_SHA256" ./offline-lifecycle
```

The signed proxy archive requires `dpkg-deb` and a compatible Linux x86-64 host ABI. The runner extracts only the selected signed packages with `dpkg-deb -x` into a private directory, then validates the executable and libraries before launch. This operation uses neither package installation scripts nor a package repository. If the operator supplies an existing `KAVACH_EVALUATION_PROXY_ROOT`, the runner independently checks the same required file hashes. Use the automatic private extraction to reproduce the full transfer from the archive alone. The supervisor, gateway and model use loopback-only network isolation during the traced tests. The on-host extraction receipt is separate from the five gateway lifecycle phases.

Publish the signed deployment and phase hashes with the release.

```sh
python -m evaluation.qualification.pack_delivery runtime \
  --stage ./offline-lifecycle --destination ./verified-runtime \
  --candidate-commit "$COMMIT" --public-key ./kavach-qualification-public.pem \
  --public-key-sha256 "$TRUST_SHA256" --deployment-sha256 "$DEPLOYMENT_SHA256" \
  --classification qualification-candidate
(cd ./verified-runtime && sha256sum -c SHA256SUMS)
```

The delivery includes the signed description, lifecycle identity, exact measured phase receipts and the observed status of every phase. The performance and independently released blind evidence use the same deployment SHA-256 and retain their own raw receipts and scoring status. [Load measurement](load.md) · [Holdout contract](holdout_contract.md)
