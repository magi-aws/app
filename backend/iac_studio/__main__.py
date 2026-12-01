"""Start the IaC Studio web backend on loopback."""

import argparse
import os
from pathlib import Path

from dotenv import load_dotenv
import uvicorn

from .web import create_web_app


def main():
    load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1", help="Bind address; use 0.0.0.0 inside a container.")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--db", type=Path, default=os.getenv("IAC_DATABASE", "../.iac-agent/runs.sqlite"))
    frontend = parser.add_mutually_exclusive_group()
    frontend.add_argument("--frontend", type=Path, default=Path("../frontend/dist"))
    frontend.add_argument("--api-only", action="store_true")
    args = parser.parse_args()
    try:
        app = create_web_app(args.db, None if args.api_only else args.frontend.resolve())
    except (OSError, ValueError) as error:
        parser.error(str(error))
    uvicorn.run(app, host=args.host, port=args.port, workers=1, access_log=False)


if __name__ == "__main__":
    main()
