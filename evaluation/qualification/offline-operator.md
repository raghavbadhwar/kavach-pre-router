# Signed offline qualification bundle

Use a trusted checkout of the verifier, CPython 3.12 on Linux x86_64, and OpenSSL with Ed25519 support. The disconnected runner also uses Bash, `ip`, `unshare`, procfs and `strace`. The archive supplies the pinned wheels, publisher model and native CPU runtime. Reproduce qualification on a compatible host before relying on its results.

The qualification transfer archive uses the operator's Ed25519 public-key fingerprint `3f8a39bb0b3dd22965464f277aee87f2e48193206d3862e0f92003bf4505deff`. Obtain this expected fingerprint through the qualification release record and verify the separately supplied public key before extraction.

## Build with staged public artifacts

The [asset manifest](model-assets.json) names the upstream revisions, licenses, URLs and approved SHA-256 values. Staging verifies the GGUF and llama.cpp binaries against the corresponding Hugging Face LFS and GitHub Release digests and retains their licenses. The optional staging command transfers public files only. It is the networked step.

```sh
python -m evaluation.qualification.model stage --asset-dir /path/to/staging --model-variant qwen2.5-0.5b
python -m evaluation.qualification.sign \
  --private-key /private/kavach-ed25519.pem --public-key /path/to/kavach-public.pem
python -m evaluation.qualification.pack build --revision COMMIT \
  --asset-dir /path/to/staging --model-variant qwen2.5-0.5b --wheelhouse /path/to/wheelhouse \
  --private-key /private/kavach-ed25519.pem --public-key /path/to/kavach-public.pem \
  --archive /path/to/kavach-qualification-linux-x86_64-cp312.tar.gz
```

The archive writes a signed, canonical file manifest plus the committed source, wheels and verified model assets. Its `baseline/` contains the actual `20cda8f` gateway and the three evaluation modules needed to run it. Use the model variant selected before qualification when staging and building. Signatures authenticate the artifacts with the operator's Ed25519 key. The key-generation command prints the SHA-256 fingerprint of the DER public key. Distribute the fingerprint through a trusted channel and the public key separately. The archive contains neither signing key. The same source, assets, wheels and signing key produce the same archive bytes.

New archives use manifest schema 2 and include `assets/sbom.cdx.json` in the signed file inventory. The CycloneDX 1.6 SBOM identifies the gateway revision and Python lock digest, each bundled wheel's version and available license declarations and notice files, the pinned model and native inference runtime, and any selected Debian proxy packages and accompanying source and license files. Each component records the path and SHA-256 of a shipped artifact. Wheel notices stay inside their wheels. The archive inventory covers the application source and archived baseline by file. The host supplies the OS and Python runtime. [CycloneDX 1.6 format](https://cyclonedx.org/docs/1.6/json/)

Use the trusted current verifier for schema 2. The verification and installation commands below check the SBOM against the signed archive inventory and lock. The delivery includes an identical inspectable `sbom.cdx.json` and records its SHA-256 in `delivery.json` and the install receipt. The verifier still accepts earlier schema 1 archives. [Third-party notices](../../docs/THIRD_PARTY_NOTICES.md)

## Verify and install with networking disconnected

From an independent trusted checkout, pin the expected public-key fingerprint before verifying. Make the extraction directory new.

```sh
kavach_qual_archive=/path/to/kavach-qualification-linux-x86_64-cp312.tar.gz
kavach_qual_root=/path/to/fresh-bundle
kavach_qual_pub=/path/to/kavach-public.pem
kavach_qual_fingerprint=REPLACE_WITH_TRUSTED_KEY_FINGERPRINT
kavach_qual_venv=/path/to/fresh-venv

python -m evaluation.qualification.pack verify --archive "$kavach_qual_archive" \
  --public-key "$kavach_qual_pub" --public-key-sha256 "$kavach_qual_fingerprint" \
  --extract "$kavach_qual_root"
cd "$kavach_qual_root/source"
KAVACH_LAB_PYTHON=$(command -v python3.12) evaluation/disconnected.sh \
  -m evaluation.qualification.egress --phase clean-install --output /path/to/install-egress.json -- \
  -m evaluation.qualification.offline install --bundle "$kavach_qual_root" --venv "$kavach_qual_venv" \
  --public-key "$kavach_qual_pub" --public-key-sha256 "$kavach_qual_fingerprint"
```

The installer rechecks the extracted signature and artifact inventory and instructs pip to use hash-locked local wheels exclusively. Keep the virtual environment, private keys, SQLite state, and new evidence outside the verified bundle tree.

## Run fixture and real-model checks

For the CPython Linux x86_64 timing profile, confirm readiness and the pinned event loop and parser in the live gateway workers before the timed run. The evidence records path-free SHA-256 values for each mapped native module. Run it from the verified source with the clean environment's Python.

```sh
export KAVACH_LAB_PYTHON="$kavach_qual_venv/bin/python"
evaluation/disconnected.sh -m evaluation.qualification.runtime_identity \
  --workers 4 --blocking-workers 1 --require-accelerated \
  --output /path/to/runtime-identity.json
```

```sh
evaluation/disconnected.sh -m evaluation.qualification.egress \
  --phase fixture-runtime --output /path/to/fixture-egress.json -- -m evaluation.demo
evaluation/disconnected.sh -m evaluation.qualification.egress \
  --phase real-model-utility --output /path/to/model-egress.json -- \
  -m evaluation.qualification.offline model-smoke --asset-dir "$kavach_qual_root/assets" \
  --model-variant qwen2.5-0.5b \
  --output /path/to/model-utility.json
evaluation/disconnected.sh -m evaluation.qualification.egress \
  --phase real-model-review --output /path/to/review-egress.json -- \
  -m evaluation.qualification.review_smoke --assets "$kavach_qual_root/assets" \
  --output /path/to/review-observed.json
```

The fixture runtime exercises the gateway through code that returns scripted synthetic responses. The real-model smoke runs live CPU inference on three fictional tasks and records the actual model outputs before marking answers correct or incorrect. Use the frozen qualification scorer for the larger task-disposition and utility claims.

The runner creates a separate network namespace with only loopback and no default route. Reviewer-generated IPv4 and IPv6 isolation probes run before the trace and are recorded separately. `strace -ff` follows child executions and socket operations, including failed non-loopback attempts. Reports include operation and destination counts and executable basenames. Payload strings and command lines are omitted. The tracer treats non-loopback attempts and unresolved destination families as failed evidence.

## Reproduce the public release checks together

Use a clean gateway checkout and a separate worktree at the recorded historical gateway revision. Build the checked-out workbench with its lockfile before disconnecting. Use the verified Python environment and staged model assets. The replay starts real loopback processes and records each command, exit status, test results and artifact hashes in `replay.json`. Run the same command again after an interruption to verify and reuse completed steps.

```sh
git worktree add --detach ../kavach-baseline 20cda8f979d8c93cfa42552ccd51187bd6ba2fb4
"$KAVACH_LAB_PYTHON" -m evaluation.qualification.release_replay \
  --baseline ../kavach-baseline --workbench ../kavach --assets "$kavach_qual_root/assets" \
  --output ../kavach-public-evidence
```

The public replay covers MaskFlow, the full gateway suite, routed disclosures, the officer workbench, recovery, interrupted upgrade and actual local inference with human approval. Independently run the blind comparison and continuous load measurement to establish the qualification score. [Blind evaluation](holdout_contract.md) · [Paired load measurement](load.md)

## Deliver the archive and released evidence

Use the lifecycle runner from the trusted checkout to produce the install, fixture, reviewed inference, recovery and upgrade records in a new staging directory. It verifies the archive before invoking the extracted installer.

```sh
evaluation/qualification/offline-lifecycle.sh \
  /path/to/kavach-qualification-linux-x86_64-cp312.tar.gz /path/to/kavach-public.pem \
  "$kavach_qual_fingerprint" /path/to/lifecycle-output
```

The runtime delivery command re-verifies the exact frozen candidate, the signed historical baseline, and the detached manifest before publishing them with the lifecycle observations. Use a new output directory. The runtime delivery contains the reproducible install artifact and its own checksums.

```sh
python -m evaluation.qualification.pack_delivery runtime \
  --stage /path/to/lifecycle-output --destination /path/to/release \
  --candidate-commit FROZEN_COMMIT --public-key /path/to/kavach-public.pem \
  --classification qualification-candidate
```

After the independent reviewer releases the holdout and score, publish their exact bytes separately. The command checks the released holdout digest and complete capture manifests. An available fixture capture goes in its own file. Omit `--baseline-real-capture` when the matched real baseline is missing. The delivery manifest exposes that limitation and preserves the actual scorecard status.

```sh
python -m evaluation.qualification.pack_delivery blind \
  --destination /path/to/release/blind --candidate-commit FROZEN_COMMIT \
  --commitment /path/to/holdout_commitment-v2.json --released-holdout /path/to/released-holdout.json \
  --candidate-capture /path/to/candidate-capture.json --score-report /path/to/score-report.json \
  --operational-evidence /path/to/operational-evidence.json \
  --baseline-real-capture /path/to/verified-matched-baseline.json
```

Include `--judgments` or `--metadata-counterfactuals` when the scoring command used either input. The packager compares each digest to the score and copies the exact inputs into the blind delivery.
