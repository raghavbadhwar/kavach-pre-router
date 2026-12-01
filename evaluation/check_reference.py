"""Verify the pinned AgentCloak release on the current machine's local Docker engine."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request

REFERENCE = Path(__file__).resolve().parents[1] / "reference" / "agentcloak-1.0.0"
LOCAL_HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def docker(*args, env=None):
    return subprocess.run(
        ["docker", *args], check=True, stdout=subprocess.PIPE, text=True, env=env
    ).stdout.strip()


def manifest(filename, digest):
    raw = (REFERENCE / "registry" / filename).read_bytes()
    if "sha256:" + hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"Release metadata checksum mismatch in {filename}")
    return json.loads(raw)


def wait_until_healthy(url, timeout=180):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with LOCAL_HTTP.open(url, timeout=3) as response:
                body = json.load(response)
            if isinstance(body, dict) and body.get("status") == "healthy":
                return
        except (OSError, ValueError, urllib.error.URLError):
            pass
        time.sleep(1)
    raise RuntimeError("The container did not report healthy before the readiness timeout.")


def run():
    # A published loopback port has to be on this machine for the probe to be valid.
    endpoint = os.environ.get("DOCKER_HOST")
    if not endpoint:
        endpoint = docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}",
                          docker("context", "show"))
    if not endpoint.startswith(("unix://", "npipe://")):
        raise RuntimeError("Select a local Docker context for this loopback readiness test.")

    platform = docker("version", "--format", "{{.Server.Os}}/{{.Server.Arch}}")
    release = json.loads((REFERENCE / "release.json").read_text())
    if platform not in release["runnable_platforms"]:
        raise RuntimeError(f"The pinned release has no runnable manifest for {platform}.")
    index = manifest("oci-index.json", release["index_digest"])
    system, arch = platform.split("/")
    target = release["runnable_platforms"][platform]["manifest_digest"]
    if not any(m.get("platform", {}).get("os") == system and
               m.get("platform", {}).get("architecture") == arch and m["digest"] == target
               for m in index["manifests"]):
        raise ValueError("The platform manifest is absent from the pinned release index.")
    config = manifest(f"linux-{arch}-manifest.json", target)["config"]["digest"]
    ref = release["repository"] + "@" + target
    print(f"Pulling the published {platform} image (about 1.15 GB on first use).",
          file=sys.stderr, flush=True)
    docker("pull", "--platform", platform, ref)
    if docker("image", "inspect", "--format", "{{.Id}}", ref) != config:
        raise RuntimeError("The locally pulled image does not match the pinned configuration.")

    name = "kavach-reference-" + secrets.token_hex(8)
    env = {**os.environ, "AGENTCLOAK_CONVERSATION_SECRET": secrets.token_hex(32)}
    # Create an anonymous volume and ephemeral loopback port for this run only.
    cid = docker("create", "--name", name, "--platform", platform, "--memory", "4g",
                 "--cpus", "2", "--read-only", "--tmpfs", "/tmp", "--cap-drop", "ALL",
                 "--security-opt", "no-new-privileges:true", "--publish", "127.0.0.1::5050",
                 "--volume", "/app/data", "--env", "AGENTCLOAK_CONVERSATION_SECRET",
                 ref, env=env)
    def readiness():
        binding = docker("port", cid, "5050/tcp")
        host, port = binding.rsplit(":", 1)
        if host != "127.0.0.1" or not port.isdigit():
            raise RuntimeError("Expected one local IPv4 port binding.")
        wait_until_healthy(f"http://127.0.0.1:{port}/")

    try:
        docker("start", cid)
        readiness()
        started = docker("inspect", "--format", "{{.State.StartedAt}}", cid)
        docker("restart", cid)
        readiness()
        restarted = docker("inspect", "--format", "{{.State.StartedAt}}", cid)
        if started == restarted:
            raise RuntimeError("Docker did not report a new process start time.")
        return {"release": release["release_tag"], "platform": platform,
                "index_digest": release["index_digest"], "manifest_digest": target,
                "config_digest": config, "first_start_utc": started,
                "after_restart_utc": restarted, "startup": "healthy", "restart": "healthy"}
    finally:
        docker("rm", "--force", "--volumes", cid)


if __name__ == "__main__":
    try:
        print(json.dumps(run(), indent=2))
    except FileNotFoundError as error:
        if error.filename == "docker":
            sys.exit("Docker CLI is unavailable. Start Docker Desktop on your Mac and run again.")
        raise
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"Reference check failed: {error}")
