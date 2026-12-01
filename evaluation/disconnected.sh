#!/usr/bin/env bash
# Run a local Python replay in a fresh Linux network namespace with loopback only.
set -euo pipefail

if (( $# == 0 )); then
  printf '%s\n' 'Usage: evaluation/disconnected.sh -m evaluation.privacy_replay [replay arguments]' >&2
  exit 2
fi

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
python=${KAVACH_LAB_PYTHON:-"$repo/.venv/bin/python"}
if [[ $python != /* || ! -x $python ]]; then
  printf '%s\n' 'Set KAVACH_LAB_PYTHON to an absolute path to the prepared environment Python.' >&2
  exit 2
fi

private_home=$(mktemp -d)
trap 'rm -rf -- "$private_home"' EXIT
mkdir "$private_home/tmp"
host_netns=$(readlink /proc/self/ns/net)
cd "$repo"

env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME="$private_home" \
  XDG_CONFIG_HOME="$private_home" XDG_CACHE_HOME="$private_home" TMPDIR="$private_home/tmp" \
  PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1 \
  KAVACH_LAB_PYTHON="$python" KAVACH_HOST_NETNS="$host_netns" \
  KAVACH_EVALUATION_DEPLOYMENT="${KAVACH_EVALUATION_DEPLOYMENT:-}" \
  KAVACH_EVALUATION_DEPLOYMENT_SHA256="${KAVACH_EVALUATION_DEPLOYMENT_SHA256:-}" \
  KAVACH_EVALUATION_PROXY_ROOT="${KAVACH_EVALUATION_PROXY_ROOT:-}" \
  unshare --user --map-root-user --net -- bash -c '
    set -euo pipefail
    ip link set dev lo up
    "$KAVACH_LAB_PYTHON" -I - <<'"'"'PY'"'"'
import errno
import json
import os
import socket
import subprocess
import sys


def ip_json(*arguments):
    return json.loads(subprocess.check_output(["ip", "-j", *arguments], text=True))


namespace = os.readlink("/proc/self/ns/net")
links = ip_json("link", "show")
routes = {
    family: ip_json(family, "route", "show", "table", "all")
    for family in ("-4", "-6")
}
if (
    namespace == os.environ["KAVACH_HOST_NETNS"]
    or [link["ifname"] for link in links] != ["lo"]
    or "UP" not in links[0]["flags"]
    or any(
        row.get("dev") != "lo" or row.get("dst") == "default"
        for rows in routes.values() for row in rows
    )
):
    raise SystemExit("Expected a new network namespace with only loopback routes.")

denied = {}
for family, address in (
    (socket.AF_INET, ("192.0.2.1", 443)),
    (socket.AF_INET6, ("2001:db8::1", 443)),
):
    try:
        with socket.socket(family, socket.SOCK_STREAM) as probe:
            probe.settimeout(1)
            status = probe.connect_ex(address)
    except OSError as error:
        status = error.errno
    if status not in (errno.ENETUNREACH, errno.EAFNOSUPPORT):
        raise SystemExit("Expected no route to the non-loopback documentation address.")
    denied[address[0]] = errno.errorcode[status]

print(json.dumps({
    "host_namespace": os.environ["KAVACH_HOST_NETNS"],
    "isolated_namespace": namespace,
    "interfaces_up": [link["ifname"] for link in links],
    "ipv4_routes": [row["dst"] for row in routes["-4"]],
    "ipv6_routes": [row["dst"] for row in routes["-6"]],
    "non_loopback_tcp": denied,
}), file=sys.stderr, flush=True)
PY
    exec "$KAVACH_LAB_PYTHON" "$@"
  ' -- "$@"
