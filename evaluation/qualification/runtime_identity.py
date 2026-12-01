"""Identify the Uvicorn loop and HTTP parser in live qualification workers."""

import argparse
import hashlib
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from uvicorn.config import Config

from evaluation.capture_environment import source_hash
from evaluation.qualification.load import HIGH_ASSURANCE, candidate, server_pids
from evaluation.synthetic_provider import fixture_provider


ROOT = Path(__file__).resolve().parents[2]


def configuration():
    async def placeholder(scope, receive, send):
        pass

    config = Config(placeholder, ws="none", access_log=False, server_header=False)
    config.load()
    loop = config.get_loop_factory()()
    try:
        loop_type, protocol = type(loop), config.http_protocol_class
        return {"loop": f"{loop_type.__module__}.{loop_type.__name__}",
                "http": f"{protocol.__module__}.{protocol.__name__}"}
    finally:
        loop.close()


def native_modules(pid):
    binaries = set()
    for entry in Path(f"/proc/{pid}/maps").read_text(encoding="utf-8").splitlines():
        fields = entry.split(None, 5)
        if len(fields) == 6:
            file = Path(fields[5])
            if file.suffix == ".so" and {"uvloop", "httptools"}.intersection(file.parts):
                binaries.add(file)
    modules = {}
    for file in sorted(binaries):
        package = "uvloop" if "uvloop" in file.parts else "httptools"
        with file.open("rb") as stream:
            modules[f"{package}/{file.name}"] = hashlib.file_digest(stream, "sha256").hexdigest()
    return modules


def observe(workers, blocking):
    packages = {}
    for name in ("uvicorn", "uvloop", "httptools", "h11"):
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            packages[name] = None
    with TemporaryDirectory(prefix="kavach-runtime-identity-") as work:
        directory = Path(work)
        with (fixture_provider() as local, fixture_provider() as external,
              candidate(directory, HIGH_ASSURANCE, local, external, workers, blocking) as (url, *_),
              httpx.Client(trust_env=False, timeout=5) as client):
            ready = client.get(url + "/readyz")
            ready.raise_for_status()
            mappings = [native_modules(pid) for pid in server_pids(directory / "gateway.log")]
    if len(mappings) != workers:
        raise RuntimeError("Expected lifecycle readiness evidence from each gateway worker")
    return {"packages": packages, "uvicorn_auto": configuration(), "workers": workers,
            "blocking_workers_per_process": blocking, "ready_http_status": ready.status_code,
            "worker_native_module_sha256": mappings, "gateway_source_sha256": source_hash(ROOT)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, choices=(1, 2, 4), default=4)
    parser.add_argument("--blocking-workers", type=int, default=1)
    parser.add_argument("--require-accelerated", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = observe(args.workers, args.blocking_workers)
    if args.require_accelerated and (
        result["uvicorn_auto"] != {"loop": "uvloop.Loop", "http": "uvicorn.protocols.http.httptools_impl.HttpToolsProtocol"}
        or result["packages"] != {"uvicorn": "0.55.0", "uvloop": "0.23.0", "httptools": "0.9.0", "h11": "0.16.0"}
        or any({name.partition("/")[0] for name in modules} != {"uvloop", "httptools"}
               for modules in result["worker_native_module_sha256"])
    ):
        raise SystemExit("Live worker runtime did not match the pinned accelerated stack")
    report = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output is None:
        print(report, end="")
    else:
        args.output.write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
