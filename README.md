# Kavach Pre-Router

Development brief for the local privacy gateway that can serve the existing [Kavach dossier workbench](https://github.com/raghavbadhwar/kavach). The workbench already has the application UI, tenant/matter/session vault, model policies, tender and underwriting checks, and approval flow.

- [Cloud Codex goal](CLOUD_CODEX_GOAL.md) gives a coding agent the full build sequence, release acceptance tests and a resumable stopping condition.
- [Build prompt](BUILD_PROMPT.md) describes how to record the original release and implement the independent Kavach gateway when that track is selected.
- [Reuse findings](REUSE.md) identify licensed components, interface limits and the existing Kavach files to preserve.
- [AgentCloak 1.0.0 reference](reference/agentcloak-1.0.0/README.md) supplies a digest-pinned launcher and release records. It downloads the original from the publisher for an authorized evaluation. The vendor binary and source are external.

The first measurable result for the independent gateway is a synthetic request observed at a local test provider with its seeded identifiers protected, followed by an exactly restored client response. The default on-prem policy must produce zero external calls even when the local provider fails. No paid model key is needed for that test.


## Run the original release check

On a Mac or Linux machine with a local Docker engine running and Python 3 installed, run this from the repository root for an authorized evaluation.

```sh
python3 evaluation/check_reference.py
```

The check verifies the release metadata and pulled image, starts the original on a temporary loopback port, then requests its health endpoint before and after a restart using the same container, secret and volume. It prints a JSON result and removes its temporary container and volume. Docker retains the downloaded image. Allow two CPUs and at least 4 GiB of memory for the container. This check measures runtime readiness only.
