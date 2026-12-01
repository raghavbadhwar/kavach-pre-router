import argparse

import uvicorn

from .app import create_app, read_key
from .security import Scope, issue_token


def main():
    parser = argparse.ArgumentParser(description="Start the loopback Kavach gateway.")
    parser.add_argument("--port", type=int, default=3916)
    parser.add_argument("--issue-token", nargs=3, metavar=("TENANT", "MATTER", "SESSION"),
                        help="Issue a local on-premises credential to an authorized caller.")
    args = parser.parse_args()
    if args.issue_token:
        print(issue_token(read_key("KAVACH_GATEWAY_SIGNING_KEY_FILE"), Scope(*args.issue_token)))
        return
    uvicorn.run(create_app(), host="127.0.0.1", port=args.port, access_log=False,
                ws="none", server_header=False)


if __name__ == "__main__":
    main()
