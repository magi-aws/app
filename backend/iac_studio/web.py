"""Compose IaC's run API and the Studio frontend."""

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from iac_agent.api import create_app
from iac_agent.service import RunService, RunStore
from iac_agent.telemetry import configured_telemetry
from iac_agent.workflow import configured_workflow

from .chat import add_chat_route
from .resources import add_resource_route


def create_web_app(database: Path, frontend: Path | None) -> FastAPI:
    if frontend is not None and not ((frontend / "index.html").is_file() and (frontend / "assets").is_dir()):
        raise ValueError(f"Chưa tìm thấy bản build frontend trong {frontend}. Chạy npm run build trước.")

    service = RunService(RunStore(database), configured_workflow(), telemetry=configured_telemetry())
    app = create_app(
        service,
        origin=os.getenv("IAC_ALLOWED_ORIGIN"),
        token=os.getenv("IAC_API_TOKEN"),
        allow_same_origin=frontend is not None,
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    add_chat_route(app, service)
    add_resource_route(app, service.store)
    if frontend is not None:
        app.mount("/assets", StaticFiles(directory=frontend / "assets"), name="frontend-assets")

        @app.get("/", include_in_schema=False)
        def index():
            return FileResponse(frontend / "index.html")

    return app
