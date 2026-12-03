import argparse
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import uvicorn

from .admission import SLOT_DIRECTORY_ENV, initialize_process_slots
from .app import create_app, read_key
from .reviewer import submit_document
from .security import Scope, issue_token


def main():
    parser = argparse.ArgumentParser(description="Start the loopback Kavach gateway.")
    parser.add_argument("--port", type=int, default=3916)
    parser.add_argument("--workers", type=int, choices=(1, 2, 4), default=1,
                        help="Linux Uvicorn processes sharing one admission limit (default 1).")
    parser.add_argument("--issue-token", nargs=3, metavar=("TENANT", "MATTER", "SESSION"),
                        help="Issue a local on-premises credential to an authorized caller.")
    parser.add_argument("--application", help="Application namespace for an issued credential.")
    parser.add_argument("--submit-document", type=Path, help="Summarize one document through a local gateway.")
    parser.add_argument("--token-file", type=Path, help="Private submit credential file for a document summary.")
    parser.add_argument("--gateway", help="Loopback gateway origin for a document summary.")
    parser.add_argument("--review-with-codex", action="store_true", help="Hold the typed summary for cloud review.")
    args = parser.parse_args()
    if args.submit_document is not None:
        if args.token_file is None or args.issue_token or args.application is not None:
            parser.error("--submit-document requires --token-file and cannot issue a token.")
        sys.exit(submit_document(args.gateway or "http://127.0.0.1:3916", args.token_file,
                                 args.submit_document, cloud=args.review_with_codex))
    if args.token_file is not None or args.gateway is not None or args.review_with_codex:
        parser.error("Document options require --submit-document.")
    if args.issue_token:
        print(issue_token(read_key("KAVACH_GATEWAY_SIGNING_KEY_FILE"),
                          Scope(*args.issue_token, application=args.application)))
        return
    if args.application is not None:
        parser.error("--application requires --issue-token.")
    server = dict(host="127.0.0.1", port=args.port, access_log=False, ws="none", server_header=False)
    if SLOT_DIRECTORY_ENV in os.environ:
        parser.error(f"{SLOT_DIRECTORY_ENV} is reserved for the gateway supervisor.")
    if args.workers == 1:
        uvicorn.run(create_app(), **server)
        return
    if sys.platform != "linux":
        parser.error("Multiple gateway workers require Linux.")
    limit = int(os.getenv("KAVACH_MAX_IN_FLIGHT", "16"))
    if not 1 <= int(os.getenv("KAVACH_BLOCKING_WORKERS", "4")) <= limit:
        parser.error("Set the blocking worker count between one and the shared admission limit.")
    with TemporaryDirectory(prefix="kavach-admission-") as directory:
        initialize_process_slots(Path(directory), limit)
        os.environ[SLOT_DIRECTORY_ENV] = directory
        try:
            uvicorn.run("kavach_prerouter.app:create_app", factory=True, workers=args.workers, **server)
        finally:
            os.environ.pop(SLOT_DIRECTORY_ENV, None)


if __name__ == "__main__":
    main()
