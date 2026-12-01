import argparse

import uvicorn

from .app import create_app


def main():
    parser = argparse.ArgumentParser(description="Start the loopback Kavach gateway.")
    parser.add_argument("--port", type=int, default=3916)
    args = parser.parse_args()
    uvicorn.run(create_app(), host="127.0.0.1", port=args.port, access_log=False,
                ws="none", server_header=False)


if __name__ == "__main__":
    main()
