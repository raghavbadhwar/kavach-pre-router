# Security and privacy

[Back to ClearVault](README.md)

## Intended use

ClearVault is a loopback-only research prototype for synthetic document review. It is not a production security gateway, certified compliance system, legal advice service, or independently audited privacy product. Do not expose this application to the public internet or submit real confidential client material without further engineering and independent assessment.

## Implemented boundaries

- Server scripts bind to 127.0.0.1. The API checks the Host and Origin and rejects cross-site requests. These are application controls, not a substitute for network isolation.
- On-premises-only is the initial UI policy. Hosted advisory dispatch requires the cloud-allowed policy and adapter-specific gates. Host-level egress must be independently controlled.
- The vault masks supported patterns, local English-recognised entities and explicitly provided sensitive terms. Placeholder mappings use AES-256-GCM and are scoped to a matter, tenant, session and expiry. This does not guarantee complete anonymisation.
- Hosted model adapters receive a closed projection containing opaque evidence IDs, statuses, unit categories and counts. They do not receive raw source text, exact financial amounts, raw identifiers or quotes through that projection. Metadata can still be sensitive.
- Model responses are validated and evidence-bound. The deterministic disposition and human sign-off sequence remain distinct from advisory output.
- Matters are held in server memory and expire after 30 minutes. Demo identities or separate configured local role keys are not enterprise authentication.

## Important limitations

| Risk | Boundary / required control |
| :--- | :--- |
| Missed sensitive entities | Masking is best-effort. Local previews may retain sensitive data; use only reviewed, synthetic inputs. |
| External transport | Independently configure egress, runtime isolation and applicable provider data-retention agreements. |
| Local access | Local processes, browser sessions, logs, exports and host compromise are outside a complete production threat model. |
| Audit integrity | The JSON fingerprint detects modification relative to a trusted original digest, but is unsigned and cannot establish authenticity or non-repudiation alone. |
| Availability and retention | The standalone demo uses in-memory matter storage. The air-gapped profile stores scoped matters locally in encrypted SQLite. Site backup and governed retention require operator configuration and verification. |
| Identity and approvals | Demo keys and local role separation are not an enterprise identity or access-management system. |
| Review reliability | Supported structured rules and exact quotations do not establish correctness of arbitrary document interpretation or legal conclusions. |
| Dependencies | A dependency review and independent security testing are required before deployment. |

The Codex CLI path is for built-in synthetic fixtures only; it is not a zero-data-retention attestation. Read [model integrations](docs/integrations.md) before configuring any advisory runtime.

## Reporting a concern

Please report suspected vulnerabilities privately to the repository maintainer. Avoid posting client data, credentials, raw source documents or exploit details in a public issue. Share a minimal synthetic reproduction, affected code path, observed behaviour and expected boundary.
