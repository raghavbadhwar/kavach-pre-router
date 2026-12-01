"""Supervise four unmodified loopback gateway workers behind pinned HAProxy."""

import argparse
import hashlib
import os
from pathlib import Path
import platform
import signal
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

import httpx
import uvicorn

from kavach_prerouter.admission import SLOT_DIRECTORY_ENV, initialize_process_slots


WORKERS = 4
RUNTIME = (
    ("usr/sbin/haproxy", "haproxy", "a57e9806ab51c75197059e5d5fc5ba6f484a952b71dfdca12cf8a4d900d35b8d"),
    ("usr/lib/x86_64-linux-gnu/libopentracing-c-wrapper.so.0.1.1", "libopentracing-c-wrapper.so.0",
     "24f0334b0340b2261f3ccf00635553002da666dc75c8466b62a3abd3cbbd5284"),
    ("usr/lib/x86_64-linux-gnu/libopentracing.so.1.6.0", "libopentracing.so.1",
     "79dc32b3c22bdefb9763e0cfd5c105ee4593bd0f68c0229480a36b04bc821e78"),
)


def stage_runtime(extracted, private):
    """Load only verified bytes into the private executable and library search directory."""
    assets = {}
    for original, destination, expected in RUNTIME:
        try:
            payload = (extracted / original).read_bytes()
        except OSError:
            raise RuntimeError("HAProxy runtime integrity check failed.") from None
        if hashlib.sha256(payload).hexdigest() != expected:
            raise RuntimeError("HAProxy runtime integrity check failed.")
        assets[destination] = payload
    for name, payload in assets.items():
        path = private / name
        path.write_bytes(payload)
        path.chmod(0o500 if name == "haproxy" else 0o400)
    return private / "haproxy"


def proxy_config(port, workers):
    servers = "".join(f"  server worker{index} 127.0.0.1:{worker_port}\n"
                      for index, worker_port in enumerate(workers, start=1))
    return f"""global
  nbthread 1
  maxconn 512
  httpclient.resolvers.disabled on
  stats socket unix@proxy.stats mode 600 level user

defaults
  mode tcp
  timeout connect 2s
  timeout client 365s
  timeout server 365s
  retries 0

frontend authenticated_gateway
  bind 127.0.0.1:{port}
  default_backend workers

backend workers
  balance leastconn
{servers}
# Reserve the default section without nameservers so startup never loads resolv.conf.
resolvers default
"""


def launch_worker(environment):
    # Bind before launching so another process cannot claim a selected backend port.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(256)
        descriptor = listener.fileno()
        port = listener.getsockname()[1]
        args = [sys.executable, "-m", "evaluation.qualification.leastconn", "--worker-fd", str(descriptor)]
        process = subprocess.Popen(args, env=environment, pass_fds=(descriptor,))
    return process, port


def wait_for_workers(processes, ports, stop):
    remaining = set(ports)
    deadline = time.monotonic() + 30
    with httpx.Client(trust_env=False, timeout=0.4) as client:
        while remaining and not stop() and time.monotonic() < deadline:
            if any(process.poll() is not None for process in processes):
                return False
            for port in tuple(remaining):
                try:
                    if client.get(f"http://127.0.0.1:{port}/readyz").status_code == 200:
                        remaining.remove(port)
                except httpx.HTTPError:
                    continue
            if remaining:
                time.sleep(0.05)
    return not remaining and not stop()


def stop_children(children):
    # The frontend is last to start and first to stop accepting requests.
    for process in reversed(children):
        if process.poll() is None:
            process.terminate()
    deadline = time.monotonic() + 4
    for process in reversed(children):
        try:
            process.wait(timeout=max(0.0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=1)


def serve(extracted, port, stop):
    limit = int(os.getenv("KAVACH_MAX_IN_FLIGHT", "16"))
    blocking = int(os.getenv("KAVACH_BLOCKING_WORKERS", "4"))
    if not 1 <= blocking <= limit or SLOT_DIRECTORY_ENV in os.environ:
        raise RuntimeError("Invalid gateway admission configuration.")
    with TemporaryDirectory(prefix="kavach-admission-balanced-") as location:
        directory = Path(location)
        runtime = directory / "runtime"
        runtime.mkdir(mode=0o700)
        proxy = stage_runtime(extracted, runtime)
        initialize_process_slots(directory, limit)
        environment = {**os.environ, SLOT_DIRECTORY_ENV: str(directory)}
        children, worker_ports = [], []
        try:
            for _ in range(WORKERS):
                process, worker_port = launch_worker(environment)
                children.append(process)
                worker_ports.append(worker_port)
            if not wait_for_workers(children, worker_ports, stop):
                return 0 if stop() else 1
            config = directory / "haproxy.cfg"
            config.write_text(proxy_config(port, worker_ports), encoding="utf-8")
            native_environment = {"PATH": os.defpath, "LD_LIBRARY_PATH": str(runtime)}
            children.append(subprocess.Popen([str(proxy), "-db", "-f", str(config)],
                                             cwd=directory, env=native_environment))
            while not stop():
                if any(process.poll() is not None for process in children):
                    print("A gateway topology child exited. Stopping the frontend and workers.", file=sys.stderr)
                    return 1
                time.sleep(0.1)
            return 0
        finally:
            stop_children(children)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=3916)
    parser.add_argument("--proxy-root", type=Path)
    parser.add_argument("--worker-fd", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if sys.platform != "linux" or platform.machine() != "x86_64":
        parser.error("This pinned topology requires Linux x86-64.")
    if args.worker_fd is not None:
        if SLOT_DIRECTORY_ENV not in os.environ:
            parser.error("Only the gateway supervisor starts backend workers.")
        with socket.socket(fileno=args.worker_fd) as listener:
            config = uvicorn.Config("kavach_prerouter.app:create_app", factory=True, access_log=False,
                                    ws="none", server_header=False)
            uvicorn.Server(config).run(sockets=[listener])
        return 0
    if args.proxy_root is None or not 1 <= args.port <= 65535:
        parser.error("Supply --proxy-root and a valid loopback port.")
    stopping = False

    def request_stop(*_):
        nonlocal stopping
        stopping = True

    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, request_stop)
    try:
        return serve(args.proxy_root, args.port, lambda: stopping)
    except (RuntimeError, ValueError, OSError) as error:
        print(f"Gateway topology failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
