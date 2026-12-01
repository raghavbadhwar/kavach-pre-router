"""Run the public paired load driver with the deployable balanced topology."""

import argparse
import asyncio
from collections import Counter
from contextlib import contextmanager
import csv
import json
import os
from pathlib import Path
import socket
import subprocess
import sys

from evaluation.qualification import load


def worker_slots(log):
    counts = Counter()
    for pid in load.server_pids(log):
        for entry in Path(f"/proc/{pid}/fd").iterdir():
            try:
                target = Path(os.readlink(entry))
            except FileNotFoundError:
                continue
            if target.name.startswith("slot-") and target.parent.name.startswith("kavach-admission-balanced-"):
                counts[pid] += 1
    return dict(counts)


def proxy_distribution(supervisor):
    direct_children = subprocess.check_output(["ps", "-o", "pid=", "--ppid", str(supervisor.pid)], text=True)
    for pid in direct_children.split():
        if Path(f"/proc/{pid}/comm").read_text().strip() == "haproxy":
            path = Path(f"/proc/{pid}/cwd").resolve(strict=True) / "proxy.stats"
            break
    else:
        raise RuntimeError("The expected pinned TCP proxy did not stay live.")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as query:
        query.settimeout(0.5)
        query.connect(str(path))
        query.sendall(b"show stat\n")
        query.shutdown(socket.SHUT_WR)
        with query.makefile(encoding="utf-8") as stream:
            stats = csv.DictReader(line.removeprefix("# ") for line in stream)
            return {row["svname"]: {"open_max": int(row["smax"]), "total": int(row["stot"])}
                    for row in stats if row["svname"].startswith("worker")}


def main():
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--proxy-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    setup, arguments = parser.parse_known_args()
    sys.argv[1:] = [*arguments, "--output", str(setup.output)]
    sidecar = setup.output.with_name(setup.output.name + ".proxy.json")
    native_service = load.service
    normal_capacity_probe = load.exercise_capacity
    evidence = {}
    worker_log = None

    @contextmanager
    def balanced_service(command, cwd, env, url, ready_path, log):
        nonlocal worker_log
        worker_log = log
        port = command[command.index("--port") + 1]
        if command[-2:] != ["--workers", "4"] or env.get("KAVACH_BLOCKING_WORKERS") != "1":
            raise RuntimeError("The balanced public comparison requires four processes with one blocking worker each.")
        launch = [sys.executable, "-m", "evaluation.qualification.leastconn", "--port", port,
                  "--proxy-root", str(setup.proxy_root.resolve())]
        try:
            with native_service(launch, cwd, env, url, ready_path, log) as supervisor:
                yield supervisor
                evidence["worker_connections"] = proxy_distribution(supervisor)
                evidence["worker_pids"] = load.server_pids(log)
        finally:
            sidecar.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")

    async def capacity_probe(workers, url, local, cases, authorization, expectations):
        pending = asyncio.create_task(normal_capacity_probe(workers, url, local, cases, authorization, expectations))
        try:
            while not pending.done():
                if local.hold is not None and not local.hold.is_set() and len(local.calls) == 16:
                    evidence["held_locks_per_worker"] = worker_slots(worker_log)
                    break
                await asyncio.sleep(0.001)
        finally:
            result = await pending
        if sum(evidence.get("held_locks_per_worker", {}).values()) != 16:
            raise AssertionError("Did not observe all sixteen shared admission slots.")
        return result

    load.service = balanced_service
    load.exercise_capacity = capacity_probe
    return load.main()


if __name__ == "__main__":
    raise SystemExit(main())
