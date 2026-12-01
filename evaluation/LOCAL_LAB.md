# Kavach structural privacy lab

This record covers the earlier structural masking experiment. For the current six-task gateway, signed 69-wheel runtime, actual local model and workbench, use the [frozen release guide](qualification/RELEASE_V4.md).

The transfer archive includes the gateway, its tests, a fictional labeled corpus, a loopback echo provider, a release baseline, observed results and 67 hash-locked Python wheels. No accounts or model downloads are needed. The echo provider makes visible exactly what an inference provider would receive. It does not perform inference.

## Run the archive

Use CPython 3.12 on Linux x86_64 with glibc 2.34 or newer. The disconnected runner needs Bash, iproute2, util-linux, procfs and permission to create unprivileged user and network namespaces. The tested machine had glibc 2.41. The archive supplies Python dependencies. The interpreter and operating system tools come from the host.

```sh
sha256sum -c kavach-local-lab-linux-x86_64-cp312.tar.gz.sha256
tar -xzf kavach-local-lab-linux-x86_64-cp312.tar.gz
cd kavach-lab
python3.12 -m venv .venv
evaluation/disconnected.sh -m pip --isolated --disable-pip-version-check --no-cache-dir install \
  --no-index --only-binary=:all: --require-hashes \
  --find-links=kavach-python-wheelhouse/wheelhouse -r requirements.lock
evaluation/disconnected.sh -m pip check
evaluation/disconnected.sh -m evaluation.privacy_replay --output my-capture.json
evaluation/disconnected.sh -m pytest -q
```

The runner verifies a new network namespace, loopback as the only interface, and the absence of a default route. It checks non-loopback IPv4 and IPv6 connectivity using documentation addresses. All synthetic clients, the gateway process and the two provider listeners run inside that namespace. Namespace setup errors stop the run. The runner isolates networking and uses a temporary home directory. It shares the host filesystem. Private keys, SQLite mappings and process logs created by the replay live in a temporary directory that is removed when it exits.

## Inspect the data

- [Input corpus](privacy_cases.json) contains three banking, three legal and three personal cases, including three Hindi-language records. Each has an original text, structural identifiers, confidential phrases and neutral controls.
- [Candidate capture](privacy-observed.json) contains exact UTF-8 provider request bodies and authorized responses. The evaluator resolves the actual provider tokens inside the disposable test vault to determine how much of each labeled occurrence was covered. A partially covered phrase receives its own score. On another run, random placeholder values will differ.
- [Release baseline capture](privacy-baseline.json) preserves a regression in `7cefd26`. In the same banking record, the old service partially protected one spelling of a GSTIN and fully protected its second occurrence. The updated gateway covers both. The baseline command below deliberately returns a failing exit status for the structural gate and still writes its report.
- [Environment](environment.json) records Python, SQLite, OpenSSL, package versions, CPU quota, source and corpus fingerprints. [Network observation](network-observed.json) records the isolation checks for the candidate capture.

| Result on the nine labeled texts | Release baseline | Updated gateway |
| --- | ---: | ---: |
| Structural identifier occurrences fully masked | 18/19 | 19/19 |
| Contextual phrases fully / partly / visibly unmasked | 0 / 6 / 12 | 0 / 6 / 12 |
| Neutral controls preserved | 18/18 | 18/18 |
| Exact authorized echoes | 9/9 | 9/9 |
| Simulated external provider requests | 0 | 0 |

The contextual labels include health details, private relationships and privileged matter descriptions. A successful process exit requires structural protection, exact echoes, preserved controls and routing success. Read the contextual scores separately. These hand-authored examples measure the listed spans only. They cannot establish general detection accuracy or quantify reidentification risk.

## Reproduce the comparison

From the extracted archive root, with the environment installed above:

```sh
export KAVACH_LAB_PYTHON="$PWD/.venv/bin/python"
baseline/evaluation/disconnected.sh -m evaluation.privacy_replay --output ../my-baseline.json
```

The timing benchmark generates seven workloads, with a short control and 64 rows of repeated or unique emails in each domain. Each request has a fresh matter scope. Timing covers the actual loopback POST through receipt of the full HTTP body. Workload construction and result checks run outside the timer. Each build ran three warm-up rounds and 20 measured rounds per scenario. The timing captures below came from separate sequential runs in the ordinary host network namespace using only loopback listeners. To run timing under network isolation:

```sh
baseline/evaluation/disconnected.sh -m evaluation.local_vault_bench > my-baseline-timings.json
evaluation/disconnected.sh -m evaluation.local_vault_bench > my-candidate-timings.json
evaluation/disconnected.sh -m evaluation.capture_environment \
  --release-base 7cefd26d9a7366af3fc5712eb88871238033a8be --output my-environment.json
```

The [baseline timings](vault-bench-baseline.json) and [candidate timings](vault-bench-optimized.json) include all samples. Repeated-email median latency fell in each domain. Bank and legal unique-email median latency rose. Each build restored 161/161 echoes including warm-ups and recorded zero simulated external provider calls. These are single-client fixture measurements on one host. The candidate measurements preceded its commit and carry the parent Git revision plus the SHA-256 of the effective source files.

On 1 December 2026, a fresh CPython 3.12.14 environment installed the 67 wheels from the staged transfer bundle inside a loopback-only namespace. `pip check` passed. The full gateway suite passed 70 tests and 52 subtests in 44.21 seconds. Separate disconnected baseline and candidate replays reproduced every saved span score on all nine cases.
