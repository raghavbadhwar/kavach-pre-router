"""Stage pinned public assets explicitly, or run the verified model on loopback."""

import argparse
import hashlib
import json
import os
import subprocess
import tarfile
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory


MODEL_NAME = "kavach-qualification-local"
DEFAULT_VARIANT = "qwen2.5-0.5b"
MANIFEST = Path(__file__).with_name("model-assets.json")


def asset_records(variant=DEFAULT_VARIANT):
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    model = manifest["models"][variant]
    runtime = manifest["runtime"]
    files = {key: manifest["files"][key] for key in (model["artifact"], model["notice"],
                                                    runtime["artifact"], runtime["notice"])}
    return {"variant": variant, "model": model, "runtime": runtime, "files": files}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_assets(directory, variant=DEFAULT_VARIANT):
    records = asset_records(variant)
    for filename, evidence in records["files"].items():
        if digest(directory / filename) != evidence["sha256"]:
            raise ValueError(f"Model artifact checksum mismatch for {filename}")
    return records


def stage(directory, variant=DEFAULT_VARIANT):
    directory.mkdir(parents=True, exist_ok=True)
    for filename, evidence in asset_records(variant)["files"].items():
        destination = directory / filename
        if destination.is_file() and digest(destination) == evidence["sha256"]:
            continue
        temp = destination.with_suffix(destination.suffix + ".part")
        try:
            subprocess.run([
                "curl", "--fail", "--silent", "--show-error", "--location", "--proto", "=https",
                "--proto-redir", "=https", "--retry", "2", "--max-time", "900", "--output", str(temp),
                evidence["url"],
            ], check=True)
            if digest(temp) != evidence["sha256"]:
                raise ValueError(f"Downloaded artifact checksum mismatch for {filename}")
            temp.replace(destination)
        finally:
            temp.unlink(missing_ok=True)
    return verify_assets(directory, variant)


@dataclass
class RecordedModel:
    url: str
    requests: list = field(default_factory=list)
    runtime_pid: int | None = None


@contextmanager
def record_model(upstream):
    """Capture exact synthetic request bytes and relay them unchanged to llama.cpp."""
    import httpx

    model = RecordedModel("")
    with httpx.Client(trust_env=False, follow_redirects=False, timeout=120) as client:
        class CaptureHandler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                self.relay(b"")

            def do_POST(self):
                size = int(self.headers.get("Content-Length", "0"))
                if size < 0 or size > 1_048_576:
                    self.send_error(413)
                    return
                self.relay(self.rfile.read(size))

            def relay(self, body):
                if self.path not in {"/health", "/v1/chat/completions", "/v1/models"}:
                    self.send_error(404)
                    return
                content_type = self.headers.get("Content-Type", "application/json")
                response = client.request(
                    self.command, upstream + self.path, content=body,
                    headers={"Content-Type": content_type},
                )
                model.requests.append({
                    "method": self.command, "path": self.path, "body": body,
                    "content_type": content_type, "status": response.status_code,
                    "response": response.content,
                })
                self.send_response(response.status_code)
                self.send_header("Content-Type", response.headers.get("Content-Type", "application/json"))
                self.send_header("Content-Length", str(len(response.content)))
                self.end_headers()
                self.wfile.write(response.content)

        with ThreadingHTTPServer(("127.0.0.1", 0), CaptureHandler) as listener:
            model.url = f"http://127.0.0.1:{listener.server_port}"
            thread = threading.Thread(target=listener.serve_forever, daemon=True)
            thread.start()
            try:
                yield model
            finally:
                listener.shutdown()
                thread.join()


@contextmanager
def real_model(assets, state, *, slots=4, threads=4, variant=DEFAULT_VARIANT):
    from evaluation.harness import service, unused_port

    assets = assets.resolve()
    state = state.resolve()
    state.mkdir(parents=True, exist_ok=True)
    records = verify_assets(assets, variant)
    with TemporaryDirectory(prefix="llama-runtime-", dir=state) as runtime:
        with tarfile.open(assets / records["runtime"]["artifact"]) as archive:
            archive.extractall(runtime, filter="data")
        server, = Path(runtime).glob("*/llama-server")
        port = unused_port()
        upstream = f"http://127.0.0.1:{port}"
        command = [
            str(server), "--model", str(assets / records["model"]["artifact"]),
            "--host", "127.0.0.1", "--port", str(port), "--alias", MODEL_NAME,
            "--threads", str(threads), "--parallel", str(slots), "--ctx-size", str(2048 * slots),
            "--n-gpu-layers", "0", "--temp", "0", "--seed", "1729", "--n-predict", "72", "--no-webui",
        ]
        with service(command, server.parent, dict(os.environ), upstream, "/health", state / "model.log") as process:
            with record_model(upstream) as provider:
                provider.runtime_pid = process.pid
                yield provider


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("stage", "verify"))
    parser.add_argument("--asset-dir", type=Path, required=True)
    parser.add_argument("--model-variant", default=DEFAULT_VARIANT)
    args = parser.parse_args()
    operation = stage if args.action == "stage" else verify_assets
    result = operation(args.asset_dir, args.model_variant)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
