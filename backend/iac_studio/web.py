"""Application composition root: conversations and frontend with an optional engine adapter."""

from contextlib import asynccontextmanager
import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .chat import add_chat_route
from .engine import configured_engine
from .engine.routes import add_engine_routes
from .http import create_api
from .llm.configuration import configured_providers
from .resources import add_resource_route
from .operations import OperationsService, add_operations_routes


def create_web_app(database: Path, frontend: Path | None, *, engine=None) -> FastAPI:
    if frontend is not None and not ((frontend / "index.html").is_file() and (frontend / "assets").is_dir()):
        raise ValueError(f"Chưa tìm thấy bản build frontend trong {frontend}. Chạy npm run build trước.")

    # Provider configuration is local to this backend, never fetched from an engine.
    model, _guardrail = configured_providers()
    engine = engine if engine is not None else configured_engine(database)
    from .assistant.repository import ConversationRepository
    from .assistant.routing import IntentRouter
    from .assistant.service import AssistantService
    from .assistant.tools import AssistantTools
    from .assistant.routes import add_assistant_routes

    @asynccontextmanager
    async def lifespan(_app):
        try:
            yield
        finally:
            await run_in_threadpool(engine.close)

    app = create_api(lifespan=lifespan, origin=os.getenv('IAC_ALLOWED_ORIGIN'), token=os.getenv('IAC_API_TOKEN'))
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost'])
    app.state.engine = engine
    add_engine_routes(app, engine)
    add_resource_route(app, engine)
    if engine.mode == 'embedded':
        add_chat_route(app, engine.runs)
    app.state.assistant = AssistantService(ConversationRepository(database), AssistantTools(engine), IntentRouter(model))
    add_assistant_routes(app, app.state.assistant)
    add_operations_routes(app, OperationsService(app.state.assistant.repository, engine, model))
    if frontend is not None:
        app.mount("/assets", StaticFiles(directory=frontend / "assets"), name="frontend-assets")

        @app.get("/", include_in_schema=False)
        def index():
            return FileResponse(frontend / "index.html")

    return app
