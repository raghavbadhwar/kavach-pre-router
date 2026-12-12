# Run one compatible command through Kavach

Use `connect` with a trusted program that reads `OPENAI_BASE_URL` and
`OPENAI_API_KEY` and supports the [assistant API](assistant.md). The program
must select `kavach-private`. The launcher also sets `OPENAI_MODEL` for programs
that read it. The Python SDK requires an explicit model argument.

Run `./setup-kavach.sh` and start `./kavach-data/assist/kavach serve`. From a
second terminal in the checkout, try this synthetic example.

```sh
D=./kavach-data/assist
"$D/kavach" connect -- "$D/.venv/bin/python" - <<'PY'
import os
from openai import OpenAI

with OpenAI(max_retries=0) as client:
    result = client.responses.create(
        model=os.environ["OPENAI_MODEL"],
        input="Repeat this contact exactly: avery.fixture@example.invalid",
    )
    assert result.kavach_verification["state"] == "masked"
    print(result.output_text)
PY
```

For another command use `kavach connect -- program [arguments]`. Specify
`--gateway http://127.0.0.1:3916` before the separator to choose a different
trusted loopback port. Never use a port controlled by someone else. The launcher
checks the submit-only assistant credential against the gateway's model list
before launching. Unavailable gateways, revoked credentials and reveal-capable
tokens stop the launch. Gateway policy still determines local or approved
cloud routing. The process only receives masked answers.

The command inherits a small set of standard environment settings plus the
local base URL, assistant model and short-lived submit token. This leaves
the invoking shell and client config untouched. The token is visible to the
child, its descendants and potentially other processes under the same account.
Keep environment dumps, debug logs and secrets out of agent context. Relaunch
after renewing the credential. For the default local setup run
`./setup-kavach.sh --no-install`. For a connected installation also pass the
original `--cloud --data-dir DIR` options.

**Scope.** This is process configuration. It cannot constrain programs that
ignore the environment, override URLs, load their own credentials, use fallback
providers, send telemetry or open independent connections. Direct Codex,
Claude Code and Hermes traffic is outside this guarantee. See
[their MCP configuration](agent-setup.md) for explicit tool calls. Do not run
untrusted programs under the operator's account. For enforced isolation, restrict
client egress to the gateway and separate the client account and filesystem
from the gateway keys, vault and human token. For that account, install the
client package and use `python -m kavach_prerouter.connect /private/agent.token -- program`
with only the submit credential provisioned.

For a trusted single-file Python program on Linux, the [isolated SDK
example](../examples/isolated_sdk/README.md) puts the client in a separate
network namespace. A host relay allows three gateway routes. The example
requires bubblewrap and runs separately from `connect`.
