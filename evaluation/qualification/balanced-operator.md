# Optional balanced Linux gateway

This topology runs the same gateway application in four loopback Uvicorn processes. HAProxy distributes persistent TCP connections at the front. It does not parse HTTP, change request bytes, retry an upstream, or handle credentials. The unmodified application authenticates every request. The four processes share the same private admission directory and configured limit of 16. The processes use the operator's existing vault, revocation ledger, and file-based signing and storage keys.

Use the exact verified runtime bundle and authenticate the matching HAProxy kit with its signed manifest, Debian Release and package indexes. Check `SHA256SUMS` before extracting the three pinned `.deb` files into a private directory with `dpkg-deb -x`. The kit includes exact corresponding sources and redistribution notices. The supervisor checks the native executable and library hashes independently and loads copies in a private directory. Other native libraries are supplied by the supported Debian host.

The configuration uses literal loopback addresses, disables HAProxy's internal HTTP client's resolver, and declares an empty default resolver section. This prevents the separate native startup resolver from reading the host's DNS configuration.

```sh
export KAVACH_BLOCKING_WORKERS=1
export KAVACH_MAX_IN_FLIGHT=16
# Set the same file-backed keys, databases and loopback provider as for the native gateway.
python -m evaluation.qualification.leastconn --port 3916 --proxy-root /absolute/path/to/verified-extraction
```

The public handler opens only after all four workers pass `/readyz`. If a child exits unexpectedly, the supervisor stops the frontend and the other workers and exits nonzero. The operator can restart the same command with the same private persistent paths. A worker's admission locks release when its descriptors close. A ready restart opens fresh admission slots and reuses the original scoped data and independent revocations. Pass requests through the front port. Backend ports are ephemeral and bind only to loopback.

For a managed deployment, run the topology in one service process group or cgroup so a forced supervisor termination can stop its children together.

The paired load uses the ordinary checked-in driver, workload and provider:

```sh
evaluation/disconnected.sh -m evaluation.qualification.balanced_load \
  --proxy-root /absolute/path/to/verified-extraction \
  --profile high-assurance --gateway-workers 4 --blocking-workers 1 \
  --seconds 180 --output /absolute/path/to/new-measurement
```

An adjacent `.proxy.json` records the observed per-worker advisory locks while 16 concurrent requests are held and the proxy's own per-worker connection counts. The ordinary measurement independently checks authorization, readiness, `429` overload, sanitized provider outage and recovery, raw timings, and zero simulated external attempts. Measuring with Linux CPU affinity requires selecting the same host role mapping for both arms before timing, and keeping the single direct and gateway responder on the same CPUs.

The hard-stop drill killed the supervisor alone and observed all five children still running with a healthy frontend. Killing the owned POSIX process group then stopped all five children and closed the frontend. A fresh supervisor reopened the same private state and returned ready. Run the deployment under an owner that cleans up the complete service group, such as a systemd service with `KillMode=control-group`. This drill exercised the Linux process-group mechanism directly.
