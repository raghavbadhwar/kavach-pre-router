"""Process and synthetic fixture helpers shared by the demo and release tests."""

import contextlib
import os
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
from openai import OpenAI

from evaluation.maskflow_smoke import synthetic_identifiers
from evaluation.qualification.deployment import from_environment, gateway_launch, observed_workers

ROOT = Path(__file__).resolve().parents[1]
EMAIL = "bidder.8412@example.invalid"
CONTROL = "ref 1234 5678 9012"
VALUES = (*synthetic_identifiers().values(), EMAIL)
TENDER = (f"Fictional tender #8,412. PAN ({VALUES[1]}), GSTIN {VALUES[2]}; "
          f"Aadhaar {VALUES[0]}. Email {EMAIL}; again {VALUES[1]}. "
          f"Base ₹100 crore, rate 94.2%, bid ₹112 crore, neutral {CONTROL}.")


def unused_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def create_keys(directory):
    for filename in ("signing.key", "storage.key"):
        path = directory / filename
        if not path.exists():
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as stream:
                stream.write(secrets.token_hex(32) + "\n")
    return bytes.fromhex((directory / "signing.key").read_text().strip())


@contextlib.contextmanager
def service(command, cwd, env, url, ready_path, log):
    with log.open("ab") as stream:
        process = subprocess.Popen(command, cwd=cwd, env=env, stdout=stream, stderr=stream)
        try:
            with httpx.Client(trust_env=False) as client:
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline and process.poll() is None:
                    try:
                        if client.get(url + ready_path, timeout=1).status_code == 200:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.1)
                else:
                    raise RuntimeError(f"Fixture service failed readiness. See {log}.")
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=6)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=6)


@contextlib.contextmanager
def gateway(directory, provider, external=None, *, ttl=1800, extra_env=None):
    key = create_keys(directory)
    port = unused_port()
    url = f"http://127.0.0.1:{port}"
    env = {
        **os.environ,
        "KAVACH_GATEWAY_SIGNING_KEY_FILE": str(directory / "signing.key"),
        "KAVACH_STORAGE_KEY_FILE": str(directory / "storage.key"),
        "KAVACH_DB": str(directory / "vault.db"),
        "KAVACH_LOCAL_URL": provider.url,
        "KAVACH_TTL_SECONDS": str(ttl),
        "KAVACH_MODELS": "kavach-echo",
        "KAVACH_PROFILE": "structural",
        "KAVACH_OLLAMA_URL": provider.url,
        "KAVACH_DECIDER_URL": provider.url,
    }
    env.pop("KAVACH_SYNTHETIC_EXTERNAL_URL", None)
    if external:
        env["KAVACH_SYNTHETIC_EXTERNAL_URL"] = external.url
    if extra_env:
        env.update(extra_env)
    deployment = from_environment(ROOT)
    argv, env = gateway_launch(ROOT, port, env, deployment)
    log = directory / "gateway.log"
    offset = log.stat().st_size if log.exists() else 0
    with service(argv, ROOT, env, url, "/readyz", log) as process:
        if deployment is not None:
            observed_workers(log, process, deployment, offset=offset)
        yield url, key, process.pid


def sdk(url, token):
    return OpenAI(base_url=f"{url}/v1", api_key=token, max_retries=0,
                  http_client=httpx.Client(trust_env=False, timeout=15))


def require_protected(raw):
    for value in VALUES:
        if value.encode("utf-8") in raw:
            raise AssertionError("Provider received a seeded raw identifier.")
