# Kavach Pre-Router

Read `CLOUD_CODEX_GOAL.md` for the independent release gates, `BUILD_PROMPT.md` for the track instructions, and `REUSE.md` for upstream provenance. Use a feature branch and preserve concurrent edits. The workbench lives in `workbench/`. Run its Node.js 24 checks from that directory and the Python gateway checks from the repository root.

- Use the digest-pinned AgentCloak release only for the authorized reference check. Record its results separately from the independent gateway checks.
- Keep provider and capture fixtures fictional. Exercise API contracts through loopback processes with synthetic credentials.
- Scope reversible data to the authenticated tenant, matter, and session. Preserve expiry and protection across a process restart. Keep raw values, mappings, and secrets out of ordinary errors, audit records, and logs.
- Enforce destination policy in the sender for every attempt. The workbench owns hosted evidence projection, approval, and deterministic tender verification. Custom dossiers use the on-premises path.
- Update `requirements.in` and regenerate `requirements.lock` together when dependencies change. Keep versions and applicable notices with the dependency record.

Run the Python 3.12 checks locally with the same commands as [CI](.github/workflows/ci.yml).

```sh
python -m pip install --require-hashes -r requirements.lock
python evaluation/maskflow_smoke.py
python -m pytest -q
python -m evaluation.demo
```

Regenerate the lock with `uv pip compile requirements.in --python-version 3.12 --universal --generate-hashes --output-file requirements.lock`.

Record the verified commits and exact next command at each [release checkpoint](docs/superpowers/checkpoints.md). The owner handles merge and deployment.
