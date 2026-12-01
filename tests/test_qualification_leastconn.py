"""Exercise the optional Linux loopback broker and the unchanged gateway workers."""

import os
from pathlib import Path
import signal
import sys

import httpx
import pytest

from evaluation.harness import ROOT, create_keys, service, unused_port
from evaluation.qualification.load import server_pids
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.revocations import Revocations
from kavach_prerouter.security import Scope, issue_token


def test_proxy_configuration_disables_implicit_httpclient_dns():
    from evaluation.qualification.leastconn import proxy_config

    config = proxy_config(3916, [3917, 3918, 3919, 3920])
    assert "  httpclient.resolvers.disabled on" in config.splitlines()
    assert config.splitlines()[-1] == "resolvers default"


def test_unverified_proxy_binary_is_rejected_before_children_start(tmp_path):
    from evaluation.qualification.leastconn import stage_runtime

    root = tmp_path / "unverified"
    binary = root / "usr/sbin/haproxy"
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"synthetic unverified bytes")
    private = tmp_path / "private"
    private.mkdir()
    with pytest.raises(RuntimeError, match="HAProxy runtime integrity check failed"):
        stage_runtime(root, private)
    assert not list(private.iterdir())


@pytest.mark.skipif(
    sys.platform != "linux" or not os.environ.get("KAVACH_TEST_HAPROXY_ROOT"),
    reason="requires the pinned optional Linux HAProxy artifacts",
)
def test_balanced_workers_stop_on_failure_and_reopen_same_private_state(tmp_path):
    root = Path(os.environ["KAVACH_TEST_HAPROXY_ROOT"])
    key = create_keys(tmp_path)
    ledger = Revocations.initialize(tmp_path / "revocations.db")
    log = tmp_path / "gateway.log"
    source = b"Proposed payment: INR 1200.\nPrivate note: fictional draft."
    port = unused_port()
    url = f"http://127.0.0.1:{port}"
    command = [sys.executable, "-m", "evaluation.qualification.leastconn", "--port", str(port),
               "--proxy-root", str(root)]

    def authorization(tenant):
        scope = Scope(tenant, "same-matter", "same-session", domain="banking", task="payment-summary",
                      actor="fixture", capabilities=frozenset({"submit", "reveal"}))
        return {"Authorization": "Bearer " + issue_token(key, scope, revocations=ledger)}

    owner = authorization("owner")
    outsider = authorization("outsider")
    with fixture_provider() as local, fixture_provider() as external:
        env = {**os.environ, "KAVACH_PROFILE": "high-assurance", "KAVACH_DB": str(tmp_path / "vault.db"),
               "KAVACH_GATEWAY_SIGNING_KEY_FILE": str(tmp_path / "signing.key"),
               "KAVACH_STORAGE_KEY_FILE": str(tmp_path / "storage.key"),
               "KAVACH_REVOCATION_DB": str(ledger.path), "KAVACH_MODELS": "kavach-echo",
               "KAVACH_LOCAL_URL": local.url, "KAVACH_SYNTHETIC_EXTERNAL_URL": external.url,
               "KAVACH_BLOCKING_WORKERS": "1", "KAVACH_MAX_IN_FLIGHT": "16"}
        with service(command, ROOT, env, url, "/readyz", log) as supervisor, httpx.Client(
            base_url=url, trust_env=False, timeout=5,
        ) as client:
            first = set(server_pids(log))
            assert len(first) == 4
            upload = client.post("/v1/files", headers=owner, data={"purpose": "user_data"},
                                 files={"file": ("sample.txt", source, "text/plain")})
            assert upload.status_code == 200
            endpoint = f"/v1/files/{upload.json()['id']}/content"
            assert client.get(endpoint, headers=owner).content == source
            os.kill(min(first), signal.SIGKILL)
            assert supervisor.wait(timeout=10) != 0
            assert not any(Path(f"/proc/{pid}").exists() for pid in first)
            with pytest.raises(httpx.TransportError):
                client.get("/readyz")

        count = len(local.requests)
        with service(command, ROOT, env, url, "/readyz", log), httpx.Client(
            base_url=url, trust_env=False, timeout=5,
        ) as client:
            assert len(set(server_pids(log)) - first) == 4
            assert client.get(endpoint, headers=owner).content == source
            assert client.get(endpoint, headers=outsider).status_code == 404
            assert len(local.requests) == count
        assert external.requests == []
