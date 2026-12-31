"""Start the IaC Studio web backend on loopback."""

import argparse
import asyncio
import os
from pathlib import Path

from dotenv import load_dotenv
import uvicorn

from .web import create_web_app


async def serve(app, host, port, admin_port=None):
    """Serve the workspace and, when asked, the admin app on its own port. They stop together."""
    def server(application, on_port):
        return uvicorn.Server(uvicorn.Config(application, host=host, port=on_port, access_log=False))

    workspace = server(app, port)
    if admin_port is None:
        return await workspace.serve()
    running = [asyncio.create_task(workspace.serve())]
    while not workspace.started and not running[0].done():
        await asyncio.sleep(.02)
    if not running[0].done():
        admin = server(app.state.admin, admin_port)
        running.append(asyncio.create_task(admin.serve()))
        await asyncio.wait(running, return_when=asyncio.FIRST_COMPLETED)
        # One stopped (signal or failed bind): stop the other instead of running half an installation.
        workspace.should_exit = admin.should_exit = True
    await asyncio.gather(*running)


def main():
    load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1", help="Bind address; use 0.0.0.0 inside a container.")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--db", type=Path, default=os.getenv("IAC_DATABASE", "../.iac-agent/runs.sqlite"))
    parser.add_argument("--admin-port", type=int, help="Also serve the admin app on this port.")
    parser.add_argument("--admin-frontend", type=Path, default=Path("../frontend/dist-admin"))
    frontend = parser.add_mutually_exclusive_group()
    frontend.add_argument("--frontend", type=Path, default=Path("../frontend/dist"))
    frontend.add_argument("--api-only", action="store_true")
    args = parser.parse_args()
    try:
        app = create_web_app(args.db, None if args.api_only else args.frontend.resolve(),
                             host=args.host, admin_frontend=None if args.api_only or args.admin_port is None else args.admin_frontend.resolve())
    except (OSError, ValueError) as error:
        parser.error(str(error))
    try:
        asyncio.run(serve(app, args.host, args.port, args.admin_port))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
