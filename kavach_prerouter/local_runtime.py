"""Start the pinned CPU model for the single-host launcher, without a capture proxy."""

import os
from pathlib import Path
import signal
import socket
import subprocess
import tarfile
from tempfile import TemporaryDirectory
import time

import httpx

from evaluation.qualification.model import verify_assets
from .__main__ import main


def _stop(signum, frame):
    raise SystemExit(128 + signum)


def serve(assets):
    records = verify_assets(assets)
    with TemporaryDirectory(prefix="runtime-", dir=assets.parent) as runtime:
        with tarfile.open(assets / records["runtime"]["artifact"]) as archive:
            archive.extractall(runtime, filter="data")
        server, = Path(runtime).glob("*/llama-server")
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        command = [
            str(server), "--model", str(assets / records["model"]["artifact"]),
            "--host", "127.0.0.1", "--port", str(port), "--alias", "kavach-local",
            "--threads", "4", "--parallel", "2", "--ctx-size", "16384", "--n-gpu-layers", "0",
            "--temp", "0", "--n-predict", "512", "--no-webui", "--offline",
        ]
        signal.signal(signal.SIGTERM, _stop)
        process = subprocess.Popen(command, cwd=server.parent, env={"PATH": os.defpath, "HOME": runtime},
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            with httpx.Client(trust_env=False, timeout=1) as client:
                deadline = time.monotonic() + 60
                while process.poll() is None and time.monotonic() < deadline:
                    try:
                        if client.get(url + "/health").status_code == 200 and process.poll() is None:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.1)
                else:
                    raise SystemExit("The verified local model could not start.")
            os.environ["KAVACH_LOCAL_URL"] = url
            # CPU generation is buffered, so the first response byte can take a full turn.
            os.environ.setdefault("KAVACH_PROVIDER_READ_TIMEOUT_SECONDS", "90")
            main()
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == "__main__":
    serve(Path(os.environ["KAVACH_MANAGED_ASSETS"]).resolve())
