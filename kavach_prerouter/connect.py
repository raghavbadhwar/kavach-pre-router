"""Run one trusted OpenAI-compatible command against the local Kavach assistant."""

import argparse
import os
from pathlib import Path
import sys

import httpx

from .errors import GatewayError
from .json_input import strict_loads
from .reviewer import local_client
from .security import _unb64

# Do not inherit cloud credentials, proxy settings or SDK-specific routing overrides.
_INHERIT = ("PATH", "HOME", "USER", "TERM", "LANG", "LC_ALL", "LC_CTYPE", "VIRTUAL_ENV")


def environment(gateway, token_file):
    with local_client(gateway, token_file) as client:
        token = client.headers["Authorization"].removeprefix("Bearer ")
        _, payload, _ = token.split(".")
        # Local eligibility check only. The gateway verifies signature, policy,
        # expiration and revocation on preflight and every subsequent request.
        claims = strict_loads(_unb64(payload).decode("utf-8"))
        if (not isinstance(claims, dict) or claims.get("domain") != "privacy"
                or claims.get("task") != "assist" or claims.get("capabilities") != ["submit"]):
            raise ValueError
        response = client.get("/v1/models", headers={"X-Kavach-Agent": "1"}, timeout=5)
        response.raise_for_status()
        models = strict_loads(response.content.decode("utf-8"))
        if not isinstance(models, dict) or models.get("data") != [
            {"id": "kavach-private", "object": "model", "created": 0, "owned_by": "kavach"}
        ]:
            raise ValueError
        base = str(client.base_url.join("/v1"))

    return {**{key: os.environ[key] for key in _INHERIT if key in os.environ},
            "OPENAI_BASE_URL": base, "OPENAI_API_KEY": token, "OPENAI_MODEL": "kavach-private"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("token_file", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--gateway", default="http://127.0.0.1:3916")
    argv = sys.argv[1:] if argv is None else argv
    split = argv.index("--") if "--" in argv else len(argv)
    args = parser.parse_args(argv[:split])
    command = argv[split + 1:]
    if not command:
        parser.error("use connect [--gateway ORIGIN] -- COMMAND [ARGS...]")
    try:
        env = environment(args.gateway, args.token_file)
    except (GatewayError, httpx.HTTPError, OSError, ValueError, RecursionError):
        parser.exit(1, "Kavach connection failed. Check the local gateway and renew the agent credential.\n")
    try:
        os.execvpe(command[0], command, env)
    except (OSError, ValueError):
        parser.exit(1, "Kavach could not launch the requested command.\n")


if __name__ == "__main__":
    main()
