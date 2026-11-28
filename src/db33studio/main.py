import argparse
import os

import uvicorn
from dotenv import load_dotenv

# Load the .env in the directory you start the server from (a pip-installed
# package must not walk up from its own location inside site-packages).
load_dotenv(".env")

# Loopback by default: the UI has no authentication and the metadata database
# holds saved passwords, so a bare `db33studio` must not be reachable from the
# network. Set HOST=0.0.0.0 deliberately to share it.
LOCAL_HOST = "127.0.0.1"
DEFAULT_HOST = LOCAL_HOST
DEFAULT_PORT = 2100


def resolve_host(debug: bool) -> str:
    if debug:
        return LOCAL_HOST
    return os.getenv("HOST") or DEFAULT_HOST


def resolve_port() -> int:
    raw = os.getenv("PORT")
    if not raw:
        return DEFAULT_PORT
    try:
        return int(raw)
    except ValueError:
        raise SystemExit(f"Invalid PORT in .env: {raw!r} (expected a number)")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the FastAPI server.")
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Bind to localhost and enable auto-reload on code changes.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help=f"Port to listen on (default: $PORT or {DEFAULT_PORT}).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    uvicorn.run(
        "db33studio.server:app",
        host=resolve_host(args.debug),
        port=args.port if args.port is not None else resolve_port(),
        reload=args.debug,
    )


if __name__ == "__main__":
    main()
