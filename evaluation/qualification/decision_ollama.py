"""Run the decision replay on an authenticated local Qwen3 GGUF and an offline Ollama runtime."""

import argparse
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import httpx

from evaluation.harness import service, unused_port
from evaluation.qualification.decision_replay import run
from evaluation.qualification.egress import network_scope
from evaluation.qualification.model import digest


MODEL_SHA256 = "061b54daade076b5d3362dac252678d17da8c68f07560be70818cace6590cb1a"
ARCHIVE_SHA256 = "8eb99f9dd91c82f4c51a2c891415bfbdf07bd43f627d82514c47dfd613d2070f"
MODEL_NAME = "qwen3:1.7b"
QUANT = "Qwen3-1.7B-Q8_0.gguf"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, required=True)
    parser.add_argument("--workbench", type=Path, required=True)
    parser.add_argument("--node", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--local-deadline-seconds", type=int, choices=range(1, 61))
    args = parser.parse_args()
    network_scope()
    stage = args.stage.resolve()
    archive = stage / "ollama-linux-amd64.tar.zst"
    weights = stage / QUANT
    executable = stage / "runtime/bin/ollama"
    if digest(weights) != MODEL_SHA256 or digest(archive) != ARCHIVE_SHA256:
        raise ValueError("Decision-model staging differs from the pinned release.")
    if args.output.exists():
        raise FileExistsError(args.output)
    with TemporaryDirectory(prefix="kavach-decision-") as private:
        directory = Path(private)
        port = unused_port()
        origin = f"http://127.0.0.1:{port}"
        env = {
            **os.environ,
            "OLLAMA_MODELS": str(stage / "ollama-models"),
            "OLLAMA_HOST": origin,
            "OLLAMA_NO_CLOUD": "1",
            "OLLAMA_KEEP_ALIVE": "10m",
            "OLLAMA_NUM_PARALLEL": "1",
            "OLLAMA_CONTEXT_LENGTH": "2048",
        }
        modelfile = directory / "Modelfile"
        modelfile.write_text(
            f"FROM {weights}\nPARAMETER num_thread 4\nPARAMETER num_ctx 2048\n",
            encoding="utf-8",
        )
        with service(
            [str(executable), "serve"],
            directory,
            env,
            origin,
            "/api/tags",
            directory / "ollama.log",
        ):
            subprocess.run(
                [str(executable), "create", MODEL_NAME, "-f", str(modelfile)],
                cwd=directory,
                env=env,
                check=True,
                timeout=180,
                stdout=subprocess.DEVNULL,
            )
            with httpx.Client(base_url=origin, timeout=90, trust_env=False) as client:
                version = client.get("/api/version").raise_for_status().json()
                info = (
                    client.post("/api/show", json={"model": MODEL_NAME})
                    .raise_for_status()
                    .json()
                )
                warmup = (
                    client.post(
                        "/api/generate",
                        json={
                            "model": MODEL_NAME,
                            "prompt": "",
                            "stream": False,
                            "keep_alive": "10m",
                        },
                    )
                    .raise_for_status()
                    .json()
                )
                if not warmup.get("done"):
                    raise RuntimeError("Local decision model did not finish loading.")
            result = run(
                args.workbench.resolve(),
                args.node.resolve(),
                "local-structured",
                origin,
                deadline_seconds=args.local_deadline_seconds,
            )
            result["runtime"] = {
                "version": version,
                "archive_sha256": ARCHIVE_SHA256,
                "executable_sha256": digest(executable),
                "model_sha256": MODEL_SHA256,
                "model": MODEL_NAME,
                "source": "Qwen/Qwen3-1.7B-GGUF",
                "revision": "90862c4b9d2787eaed51d12237eafdfe7c5f6077",
                "details": info["details"],
                "capabilities": info["capabilities"],
            }
            with args.output.open("x", encoding="utf-8") as handle:
                json.dump(result, handle, ensure_ascii=False, indent=2)
                handle.write("\n")


if __name__ == "__main__":
    main()
