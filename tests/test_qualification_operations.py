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


def test_revocation_while_provider_is_working_denies_result_delivery(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from kavach_prerouter.security import Revocations, authenticate

    arrived, release = Event(), Event()

    class PausedRequests(list):
        def append(self, request):
            super().append(request)
            if request["path"] == "/v1/chat/completions":
                arrived.set()
                assert release.wait(15)

    with fixture_provider() as local, qualified_gateway(tmp_path, local) as (url, issue, _):
        local.requests = PausedRequests()
        token = issue("banking", "payment-summary", "caseworker", {"submit"})
        auth = {"Authorization": "Bearer " + token}
        ledger = Revocations(tmp_path / "revocations.db")
        key = bytes.fromhex((tmp_path / "signing.key").read_text().strip())
        scope = authenticate(key, auth["Authorization"], ledger)
        with httpx.Client(trust_env=False, timeout=20) as api, ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(api.post, url + "/v1/chat/completions", headers=auth, json={
                "model": "kavach-echo", "messages": [{"role": "user", "content": "Proposed payment: INR 3600."}],
            })
            try:
                assert arrived.wait(10)
                ledger.revoke(scope.jti)
            finally:
                release.set()
            denied = pending.result()
            assert denied.status_code == 401
            assert "3600" not in denied.text
