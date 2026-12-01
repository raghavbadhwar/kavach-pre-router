"""Run the optional upstream MaskFlow gateway against a fictional loopback provider."""

import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from evaluation.harness import ROOT, TENDER, require_protected, sdk, service, unused_port
from evaluation.synthetic_provider import fixture_provider


def main():
    with TemporaryDirectory(prefix="kavach-maskflow-probe-") as temporary, fixture_provider() as provider:
        port = unused_port()
        url = f"http://127.0.0.1:{port}"
        env = {**os.environ, "MASKFLOW_GATEWAY_OPENAI_BASE_URL": provider.url + "/v1",
               "MASKFLOW_GATEWAY_ANTHROPIC_BASE_URL": provider.url + "/v1",
               "MASKFLOW_GATEWAY_NER": "0"}
        env.pop("MASKFLOW_GATEWAY_REDIS_URL", None)
        env.pop("MASKFLOW_GATEWAY_UPSTREAM_API_KEY", None)
        with service([sys.executable, "-m", "maskflow_gateway", "--host", "127.0.0.1", "--port", str(port)],
                     ROOT, env, url, "/readyz", Path(temporary) / "probe.log"):
            with sdk(url, "synthetic-maskflow-probe") as client:
                response = client.chat.completions.create(
                    model="kavach-echo", messages=[{"role": "user", "content": TENDER}])
        assert response.choices[0].message.content == TENDER
        assert len(provider.requests) == 1
        require_protected(provider.requests[0]["body"])
    print("MaskFlow Gateway 0.2.1: one loopback provider request, zero seeded raw identifiers, exact restoration.")


if __name__ == "__main__":
    main()
