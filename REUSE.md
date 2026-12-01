# Kavach reuse decisions

Evidence reviewed on 1 December 2026. The first integration candidate is the independently licensed MaskFlow Python SDK. Use its India recognizers with Kavach's existing scope and policy. Select the full gateway only if its actual network behavior passes the same acceptance tests. The original AgentCloak release remains an independently identifiable commercial reference.

## What we can reuse from our own work

The private workbench is at [raghavbadhwar/kavach, inspected revision e442b08](https://github.com/raghavbadhwar/kavach/tree/e442b08ec3410c9922336bb8cb83beae972c1308).

| Existing file | What it already supplies | Work still worth doing |
| --- | --- | --- |
| [vault.ts](https://github.com/raghavbadhwar/kavach/blob/e442b08ec3410c9922336bb8cb83beae972c1308/src/lib/kavach/vault.ts) | AES-GCM mappings in memory with tenant, matter, session and expiry checks. Includes Aadhaar, PAN, email and IFSC patterns. | Add tested GSTIN handling, document coverage, and retain the same protection across restarts where persistent conversations are required. |
| [router.ts](https://github.com/raghavbadhwar/kavach/blob/e442b08ec3410c9922336bb8cb83beae972c1308/src/lib/kavach/router.ts) and [decision.ts](https://github.com/raghavbadhwar/kavach/blob/e442b08ec3410c9922336bb8cb83beae972c1308/src/lib/kavach/decision.ts) | On-prem and cloud-allowed modes, local execution, and a restricted hosted advisory path. | Count actual upstream calls under success, outage and retry. Retain the existing hosted projection and local default. |
| [verifier.ts](https://github.com/raghavbadhwar/kavach/blob/e442b08ec3410c9922336bb8cb83beae972c1308/src/lib/kavach/verifier.ts) and [audit.ts](https://github.com/raghavbadhwar/kavach/blob/e442b08ec3410c9922336bb8cb83beae972c1308/src/lib/kavach/audit.ts) | BigInt calculations, cited page/line evidence, dated clauses and an export fingerprint. | Extend with File #8,412 and replay tests. Document rounding and the limits of an unsigned fingerprint. |

## Reusable external components

| Candidate | Practical use | Conditions and evidence |
| --- | --- | --- |
| **MaskFlow, first choice** | Reuse the Python SDK or India recognizers. The gateway is a candidate for Chat Completions, streaming and tool arguments. The TypeScript subpackage documents a smaller generic detector set. | MIT code. Retain the notice when copying substantial portions. Review name/place data and optional models before bundling. Local pattern-mode checks below passed. The gateway itself, authenticated tenancy, restart recovery, Responses and Files parity were outside that test. [Pinned code](https://github.com/maskflow/maskflow/tree/f5e7a624546ec7591fa253436a984599f6203108) · [License](https://github.com/maskflow/maskflow/blob/f5e7a624546ec7591fa253436a984599f6203108/LICENSE) · [Gateway](https://github.com/maskflow/maskflow/blob/f5e7a624546ec7591fa253436a984599f6203108/docs/gateway.md) · [JS scope](https://github.com/maskflow/maskflow/blob/f5e7a624546ec7591fa253436a984599f6203108/packages/maskflow-js/README.md) · [Place data](https://github.com/maskflow/maskflow/blob/f5e7a624546ec7591fa253436a984599f6203108/packs/maskflow-pack-india/src/maskflow_pack_india/data/indian_places.py) |
| **Presidio, detector alternative** | Independent Aadhaar, PAN and GSTIN recognizers are present in the published analyzer wheel. Use as a comparator or substitute if the MaskFlow India pack does not fit. | MIT code. All three are disabled in the 2.2.366 default profile and configured for English. Register them explicitly. Test multilingual inputs separately. [PyPI release](https://pypi.org/project/presidio-analyzer/2.2.366/) · [Configuration](https://github.com/data-privacy-stack/presidio/blob/ab2dd2af2efca2b49a5025e4e04d741840ff7d57/presidio-analyzer/presidio_analyzer/conf/default_recognizers.yaml) · [License](https://github.com/data-privacy-stack/presidio/blob/main/LICENSE) |
| **PrivAiTe, gateway alternative** | Offers a local fake-provider verification program, request scrubbing, response restoration, and streaming code. Compare if MaskFlow's gateway does not suit the workbench. | BSD-3-Clause, release v0.8.3. Its default mappings are per request. Reuse selected parts under their notices. We inspected source only. [Pinned source and license](https://github.com/crp4222/PrivAiTe/tree/eb3eece12ff04dbdb4343b3d3eea47dbfeaa69f8) · [Verification program](https://github.com/crp4222/PrivAiTe/blob/eb3eece12ff04dbdb4343b3d3eea47dbfeaa69f8/privaite/verify.py) |
| **Fastino GLiNER2 PII, optional model** | Evaluate local named-entity detection if deterministic Indian identifier coverage leaves a measured gap in names and locations. | The independently published checkpoint is Apache-2.0 and lists seven European languages. Hindi/Hinglish accuracy needs a labeled corpus. AgentCloak names this model family. Its exact shipped weights were not matched. [Pinned model card and files](https://huggingface.co/fastino/gliner2-privacy-filter-PII-multi/tree/1cb4166094dc58fa8d836429f060d6c95f62b495) |
| **AgentCloak, vendor integration** | Keep the pinned preview for authorized evaluation. The public skill shows how to call InCountry's MCP and Portal APIs with vendor credentials. | I found no public application source grant for commercial modification. The skill repository did not show a project license. Check the applicable agreement for OEM, source or redistribution rights. [Image](https://hub.docker.com/r/agentcloak/agentcloak-pre-router) · [Public skill](https://github.com/agentcloak/skill) · [Service terms](https://incountry.com/legal/terms-of-service/) |

## What actually ran

On Python 3.12.14 the patterns-only SDK masked three invented identifiers and restored each original exactly. A neutral control passed through unchanged. The GSTIN contains the fixture PAN and was masked as one GSTIN. The test checks a local SDK result. It makes no network inference and does not measure the gateway, Hindi accuracy, cross-tenant isolation or data protection across a restart. The fixture check digits were generated using upstream helpers, so they do not independently validate the checksum algorithms.

Run from this directory in a fresh environment. Installation needs access to the Python package index. The test itself needs no provider, credentials or model weights.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r evaluation/requirements.txt
.venv/bin/python evaluation/maskflow_smoke.py
```

[Smoke test](evaluation/maskflow_smoke.py) · [Observed result](evaluation/observed.json)
