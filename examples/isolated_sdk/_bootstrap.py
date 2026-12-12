"""Runs inside the private network namespace before the trusted SDK script."""
import os
import socket
import sys


def main():
    if os.readlink("/proc/self/ns/net") == sys.argv[1] or socket.if_nameindex() != [(1, "lo")]:
        raise SystemExit("Network isolation unavailable.")
    with socket.socket() as listener, socket.socket(socket.AF_UNIX) as channel:
        listener.bind(("127.0.0.1", 0))
        listener.listen(8)
        port = listener.getsockname()[1]
        channel.settimeout(10)
        channel.connect("/handoff")
        socket.send_fds(channel, [b"L"], [listener.fileno()])
        session = channel.recv(64, socket.MSG_WAITALL)
        if len(session) != 64:
            raise SystemExit("Kavach session unavailable.")
    os.execve("/sdk/bin/python", ["/sdk/bin/python", "-IB", "/client.py"], {
        "HOME": "/tmp", "PATH": "/usr/bin", "OPENAI_MODEL": "kavach-private",
        "OPENAI_BASE_URL": f"http://127.0.0.1:{port}/v1", "OPENAI_API_KEY": session.decode("ascii"),
    })


if __name__ == "__main__":
    main()
