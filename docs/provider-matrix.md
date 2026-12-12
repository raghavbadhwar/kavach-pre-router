# OpenRouter contract replay

The [matrix](../tests/test_provider_matrix.py) exercises two fictional downstream
routes through Kavach's OpenRouter integration. The gateway loads a private key
file and reviewed-only policy, authenticates a submitter and separate reviewer,
prepares a masked email, approves the request and dispatches it. Only the HTTPX
network transport is replaced. All keys and contacts are synthetic.

| Operator selection | Human with reveal | Submit-only agent | HTTP 429 |
| --- | --- | --- | --- |
| `fixture-a` · `lab-a/alpha` | Restored | Masked | Stopped |
| `fixture-b/region` · `lab-b/beta:free` | Restored | Masked | Stopped |

All six tests verified the approved bytes, provider restriction, no fallback,
collection denial, zero-retention request, disabled storage and one-use approval.
Success cases checked receipt destination and request digest. A rate limit
produced a sanitized 502 with no retry. The six cases and 21 related checks
passed in a disconnected namespace. Socket tracing reported zero non-loopback
attempts and zero unresolved destinations.

Run from the checkout root with Python 3.12, locked dependencies, Linux network
namespace support, iproute2 and strace. Choose a new output path for each run.

```sh
out=$(mktemp -d)
bash evaluation/disconnected.sh -m evaluation.qualification.egress \
  --phase provider-matrix --output "$out/trace.json" -- \
  -m pytest -q tests/test_provider_matrix.py tests/test_connected_provider.py tests/test_assist_cloud.py
cat "$out/trace.json"
```

The offline tests above use fictional credentials. A separate
[live V5.3 run](privacy-core-v5.3.md#live-cloud-checks) used two free routes
with synthetic content and a test-only HTTPS proxy. Ongoing model availability, retention, compliance,
latency and response quality remain unverified. For a connected pilot, follow
[operator setup](assistant.md) and use fictional fixtures with an authorized
provider and model. Never submit customer data to establish compatibility.
