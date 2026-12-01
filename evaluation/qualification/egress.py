"""Audit every child network syscall in a fresh, loopback-only namespace."""

import argparse
import ipaddress
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory


CALL = re.compile(r"^([a-z][a-z0-9_]*)\(")
ADDRESS = re.compile(r'inet_addr\("([^"]+)"\)|inet_pton\(AF_INET6, "([^"]+)"')
PORT = re.compile(r"sin6?_port=htons\((\d+)\)")
EXECUTABLE = re.compile(r'^execve\("([^"]+)"')
DESTINATION_CALLS = {"connect", "sendto", "sendmsg", "sendmmsg"}


def network_scope():
    def ip_json(*arguments):
        command = ["ip", "-j", *arguments]
        return json.loads(subprocess.check_output(command, text=True))

    link_rows = ip_json("link", "show")
    route_rows = [
        row for family in ("-4", "-6") for row in ip_json(family, "route", "show", "table", "all")
    ]
    namespace = os.readlink("/proc/self/ns/net")
    host = os.environ.get("KAVACH_HOST_NETNS")
    interfaces = [row["ifname"] for row in link_rows]
    if (not host or host == namespace or interfaces != ["lo"] or "UP" not in link_rows[0]["flags"]
            or any(row.get("dev") != "lo" or row.get("dst") == "default" for row in route_rows)):
        raise RuntimeError("Run the tracer through evaluation/disconnected.sh with loopback only")
    return {"separate_network_namespace": True, "interfaces": interfaces, "default_routes": 0}


def summarize_trace(paths):
    operations = Counter()
    executables = Counter()
    destinations = Counter()
    unresolved = 0
    unix_attempts = 0
    absent_name_cache = 0
    for path in paths:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            call = CALL.match(line)
            if not call:
                continue
            operation = call.group(1)
            if operation == "execve":
                executable = EXECUTABLE.match(line)
                if executable and line.rstrip().endswith("= 0"):
                    executables[Path(executable.group(1)).name] += 1
                continue
            operations[operation] += 1
            if operation not in DESTINATION_CALLS:
                continue
            addresses = ADDRESS.findall(line)
            ports = PORT.findall(line)
            for index, pair in enumerate(addresses):
                host = next(value for value in pair if value)
                address = ipaddress.ip_address(host)
                loopback = address.is_loopback or bool(getattr(address, "ipv4_mapped", None)
                                                        and address.ipv4_mapped.is_loopback)
                port = int(ports[index]) if index < len(ports) else None
                destinations[(operation, str(address), port, loopback)] += 1
            if not addresses and re.search(r"sa_family=AF_INET6?[,}]", line):
                unresolved += 1
            if "sa_family=AF_UNIX" in line:
                unix_attempts += 1
                # libc can probe its local name cache during clean installation.
                # ENOENT proves that specific service received no request.
                if (re.search(r'sun_path="/(?:var/)?run/nscd/socket"', line)
                        and " = -1 ENOENT " in line):
                    absent_name_cache += 1
                else:
                    # Filesystem/abstract sockets can relay through a host process.
                    # Count failed attempts too, without retaining private pathnames.
                    unresolved += 1
            families = set(re.findall(r"sa_family=(AF_[A-Z0-9_]+)", line))
            if families - {"AF_INET", "AF_INET6", "AF_UNIX", "AF_NETLINK", "AF_UNSPEC"}:
                unresolved += 1
    records = [
        {"operation": operation, "address": address, "port": port, "loopback": loopback, "attempts": count}
        for (operation, address, port, loopback), count in sorted(destinations.items(), key=lambda item: str(item[0]))
    ]
    return {
        "traced_processes_and_threads": len(paths),
        "executables": dict(sorted(executables.items())),
        "socket_operations": dict(sorted(operations.items())),
        "destinations": records,
        "unix_destination_attempts": unix_attempts,
        "absent_local_name_cache_probes": absent_name_cache,
        "non_loopback_attempts": sum(row["attempts"] for row in records if not row["loopback"]),
        "unresolved_destinations": unresolved,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("python_args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    python_args = args.python_args[1:] if args.python_args[:1] == ["--"] else args.python_args
    if not python_args:
        parser.error("pass Python arguments after --")
    namespace = network_scope()
    with TemporaryDirectory(prefix="kavach-socket-trace-") as temporary:
        directory = Path(temporary)
        result = subprocess.run([
            "strace", "-ff", "-qq", "-s", "0", "-e", "trace=%network,execve", "-o", str(directory / "socket"),
            sys.executable, *python_args,
        ])
        paths = sorted(directory.glob("socket.*"))
        if not paths:
            raise SystemExit("strace did not produce process evidence")
        observation = summarize_trace(paths)
    evidence = {
        "phase": args.phase,
        "isolation": namespace,
        "tracer": "strace -ff, all child socket syscalls, payload strings omitted",
        "child_status": result.returncode,
        **observation,
    }
    args.output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    if result.returncode or observation["non_loopback_attempts"] or observation["unresolved_destinations"]:
        raise SystemExit("The traced command failed or attempted a non-loopback or unresolved connection")


if __name__ == "__main__":
    main()
