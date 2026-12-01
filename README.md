# Kavach Pre-Router

Development brief for the local privacy gateway that can serve the existing [Kavach dossier workbench](https://github.com/raghavbadhwar/kavach). The workbench already has the application UI, tenant/matter/session vault, model policies, tender and underwriting checks, and approval flow.

- [Build prompt](BUILD_PROMPT.md) describes how to record the original release and implement the independent Kavach gateway when that track is selected.
- [Reuse findings](REUSE.md) identify licensed components, interface limits and the existing Kavach files to preserve.
- [AgentCloak 1.0.0 reference](reference/agentcloak-1.0.0/README.md) supplies a digest-pinned launcher and release records. It downloads the original from the publisher for an authorized evaluation. The vendor binary and source are external.

The first measurable result for the independent gateway is a synthetic request observed at a local test provider with its seeded identifiers protected, followed by an exactly restored client response. The default on-prem policy must produce zero external calls even when the local provider fails. No paid model key is needed for that test.
