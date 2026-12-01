import json

import httpx

from evaluation.qualification.qualified_gateway import qualified_gateway
from evaluation.synthetic_provider import fixture_provider


def test_restricted_provider_diagnostics_identifies_failure_and_recovery(tmp_path):
    with fixture_provider() as local, fixture_provider() as external:
        with qualified_gateway(tmp_path, local, external) as (url, issue, _), httpx.Client(
            base_url=url, trust_env=False
        ) as client:
            operator = {"Authorization": "Bearer " + issue("banking", "payment-summary", "operator", {"operate"})}
            ordinary = {"Authorization": "Bearer " + issue("banking", "payment-summary", "worker", {"submit"})}
            route = "/internal/v1/diagnostics"
            assert client.get("/livez").status_code == 200
            assert client.get("/readyz").json()["provider"] == "unchecked"
            assert client.get(route, headers=ordinary).status_code == 403
            assert not local.requests
            assert client.get(route, headers=operator).json()["components"]["provider"]
            local.unavailable = True
            offline = client.get(route, headers=operator)
            assert offline.status_code == 503
            assert offline.json()["components"] == {"provider": False, "policy": True, "vault": True}
            local.unavailable = False
            assert client.get(route, headers=operator).status_code == 200
            assert len(local.requests) == 3 and not external.requests
        log = (tmp_path / "gateway.log").read_text()
        events = [json.loads(line.split("kavach.audit ", 1)[1])
                  for line in log.splitlines() if "kavach.audit " in line]
        assert [e["outcome"] for e in events if e["event"] == "diagnostics"] == ["ready", "degraded", "ready"]
        assert operator["Authorization"] not in log
