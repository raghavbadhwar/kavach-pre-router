# Registering a local Kavach MCP server

The installer can optionally add Kavach to an agent's MCP configuration:

```sh
./setup-kavach.sh --agent codex
./setup-kavach.sh --agent claude
./setup-kavach.sh --agent hermes
```

Setup without `--agent` does not inspect or change agent configuration. The
registered command points to the data directory's `kavach` launcher and runs
`kavach mcp`; that launcher selects the private agent credential. No provider
API key or bearer token is written into the host configuration.

Codex setup merges the `mcp_servers.kavach` entry into
`~/.codex/config.toml`. Claude Code setup merges `mcpServers.kavach` into
`~/.claude.json`. To use a different config file, pass it explicitly:

```sh
./setup-kavach.sh --agent codex --agent-config /path/to/config.toml
./setup-kavach.sh --agent claude --agent-config /path/to/claude.json
```

The installer parses and validates the existing config before changing it,
rejects a conflicting server named `kavach`, writes through an atomic replace,
and saves the previous file as `.bak` (or the next unused numbered backup).
Rerunning with the same launcher entry is idempotent. Tests exercise this
behavior against temporary config fixtures.

Hermes support writes a copyable standard MCP stdio config to
`kavach-data/assist/agent-configs/hermes-mcp.json`. It does not edit Hermes
settings because a stable documented native config path and merge format are
not established here. Provide a destination if you want the file elsewhere:

```sh
./setup-kavach.sh --agent hermes --agent-config /path/to/hermes-mcp.json
```

You can point the gateway at already staged local NER assets with
`--ner-assets DIR`. Setup installs the separately hash locked NER runtime
dependencies when installation is enabled, verifies the local assets, stores
their canonical path privately, and exports `KAVACH_ASSIST_NER_DIR` only for
`kavach serve`. Re-running setup without the option preserves the stored path.
Use `--no-install --ner-assets DIR` to update the stored path and renew credentials without installing packages.
For an external virtual environment, set `KAVACH_VENV` to its directory during setup.
V7 remembers the resolved path in the private data directory so an MCP host can start
without inheriting the shell setting. Run setup again if the environment moves.

For online installation choose one [detector](local-ner.md). Use
`--with-compact-ner` for a small English model, `--with-hybrid-ner` to add
selective GLiNER checks or `--with-gliner` for GLiNER alone. For a staged
hybrid installation, specify both `--ner-assets /path/to/compact` and
`--gliner-assets /path/to/gliner`. For the original model use either command below.

```sh
./setup-kavach.sh --with-ner
./setup-kavach.sh --with-ner --ner-assets /path/to/local-ner
```

The default staging location is `kavach-data/assist/ner-assets`. With
`KAVACH_WHEELHOUSE` set, setup installs the optional hashed lock from that
wheelhouse and verifies assets already present in the selected directory; it
does not fetch model files. If dependencies are unavailable in the wheelhouse,
setup fails before the server is launched. The assist policy JSON remains
operator managed and is not rewritten for NER.

Format references: [Codex MCP configuration](https://developers.openai.com/codex/mcp)
and [Claude Code MCP configuration](https://docs.anthropic.com/en/docs/claude-code/mcp).
Hermes documentation is available at
[hermes-agent.nousresearch.com/docs](https://hermes-agent.nousresearch.com/docs/).


## Without an MCP host

A script can call [`kavach pipe`](assistant.md#repeated-requests-from-a-script) to send JSON Lines and receive masked replies. Keep the human `ask` and `submit` commands, generated drafts and private credentials outside the agent account. MCP registration only covers calls made to this tool. It does not redirect the host’s own network requests.
