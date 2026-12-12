"""Run one trusted Python SDK script with only a private loopback IP network."""

import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory

import httpx

from kavach_prerouter.connect import environment
from kavach_prerouter.errors import GatewayError
from kavach_prerouter.json_input import strict_loads

_ROUTES = {("GET", "/v1/models"), ("POST", "/v1/chat/completions"), ("POST", "/v1/responses")}


class Handler(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass

    def send_error(self, code, *args):
        self.send_response(code)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def handle_request(self):
        if ((self.command, self.path) not in _ROUTES or self.requestline.split()[1] != self.path
                or self.headers.get_all("Authorization") != ["Bearer " + self.server.session]):
            return self.send_error(403)
        if "Transfer-Encoding" in self.headers or "Content-Encoding" in self.headers:
            return self.send_error(400)
        body = b""
        if self.command == "POST":
            sizes = self.headers.get_all("Content-Length", [])
            if (len(sizes) != 1 or not sizes[0].isdecimal() or len(sizes[0]) > 6
                    or self.headers.get_content_type() != "application/json"):
                return self.send_error(400)
            size = int(sizes[0])
            if size > 131072:
                return self.send_error(413)
            body = self.rfile.read(size)
            if len(body) != size:
                return self.send_error(400)
            data = strict_loads(body.decode("utf-8"))
            if (not isinstance(data, dict) or data.get("model") != "kavach-private"
                    or data.get("stream", False) is not False):
                return self.send_error(400)
        elif "Content-Length" in self.headers:
            return self.send_error(400)
        # Rebuild the request. No child-supplied headers or destination survive.
        with self.server.gateway.stream(self.command, self.path, content=body) as upstream:
            if upstream.status_code != 200:
                return self.send_error(upstream.status_code if 400 <= upstream.status_code <= 599 else 502)
            result = bytearray()
            for chunk in upstream.iter_raw(chunk_size=65536):
                result.extend(chunk)
                if len(result) > 2 * 1024 * 1024:
                    return self.send_error(502)
        reply = strict_loads(result.decode("utf-8"))
        if self.command == "POST" and reply.get("kavach_verification", {}).get("state") != "masked":
            return self.send_error(502)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(result)))
        self.end_headers()
        self.wfile.write(result)

    def do_POST(self):
        try:
            self.handle_request()
        except (ValueError, RecursionError):
            self.send_error(400)
        except (AttributeError, httpx.HTTPError, OSError):
            self.send_error(502)

    do_GET = do_POST


def launch(script, handoff):
    args = ["/usr/bin/bwrap", "--unshare-all", "--die-with-parent", "--new-session",
            "--clearenv", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--chdir", "/tmp"]
    for directory in ("/usr", "/lib", "/lib64", "/etc/ssl/certs", sys.base_prefix):
        if Path(directory).exists() and directory != "/":
            args.extend(["--ro-bind", directory, directory])
    args.extend(["--ro-bind", sys.prefix, "/sdk", "--ro-bind", script, "/client.py",
                 "--ro-bind", Path(__file__).with_name("_bootstrap.py"), "/bootstrap.py",
                 "--ro-bind", handoff, "/handoff", "--", "/sdk/bin/python", "-IB", "/bootstrap.py",
                 os.readlink("/proc/self/ns/net")])
    return subprocess.Popen(args, env={"PATH": "/usr/bin"})


def run(script, token_file, port):
    if sys.platform != "linux" or sys.prefix == sys.base_prefix or not script.is_file() or not 0 < port < 65536:
        raise ValueError
    origin = f"http://127.0.0.1:{port}"
    auth = environment(origin, token_file)
    headers = {"Authorization": "Bearer " + auth["OPENAI_API_KEY"], "X-Kavach-Agent": "1",
               "Content-Type": "application/json", "Accept-Encoding": "identity"}
    with (TemporaryDirectory(dir="/tmp") as temp, socket.socket(socket.AF_UNIX) as channel,
          httpx.Client(base_url=origin, headers=headers, trust_env=False, follow_redirects=False, timeout=100) as client,
          HTTPServer(("127.0.0.1", 0), Handler, bind_and_activate=False) as server):
        handoff = os.path.join(temp, "fd")
        channel.bind(handoff)
        channel.listen(1)
        channel.settimeout(10)
        process = launch(script.resolve(), handoff)
        try:
            with channel.accept()[0] as control:
                control.settimeout(5)
                message, fds, _, _ = socket.recv_fds(control, 1, 1)
                if message != b"L" or len(fds) != 1:
                    raise ValueError
                server.socket.close()
                server.socket = socket.socket(fileno=fds[0])
                if server.socket.getsockname()[0] != "127.0.0.1":
                    raise ValueError
                server.gateway = client
                server.session = secrets.token_hex(32)
                server.timeout = 0.1
                control.sendall(server.session.encode("ascii"))
            while process.poll() is None:
                server.handle_request()
            return process.returncode
        finally:
            if process.poll() is None:
                process.kill()
            process.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--token-file", type=Path, required=True)
    parser.add_argument("--port", type=int, default=3916)
    parser.add_argument("script", type=Path)
    options = parser.parse_args()
    try:
        sys.exit(run(options.script, options.token_file, options.port))
    except (OSError, ValueError, GatewayError, httpx.HTTPError):
        sys.exit("Cannot start or maintain isolated SDK session.")
