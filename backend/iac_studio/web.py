"""Application composition root: conversations and frontend with an optional engine adapter."""

from contextlib import asynccontextmanager
import os
from ipaddress import ip_address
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
from .integrations.routes import add_integration_routes
from .operations import OperationsService, add_operations_routes, add_readiness_route
from .versions import CodeVersions, add_version_routes, version_store
from .tracing import client as trace_client, flush as flush_traces


def allowed_hosts(name, default):
    return [host.strip() for host in os.getenv(name, default).split(',') if host.strip()]


def loopback(host):
    if host in {'localhost', 'admin.localhost'}:
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def require_auth(host):
    if os.getenv('IAC_AUTH_PROVIDER', 'disabled') != 'disabled':
        return
    hosts = [host]
    for name in ('IAC_ALLOWED_HOSTS', 'IAC_ADMIN_ALLOWED_HOSTS'):
        hosts.extend(allowed_hosts(name, 'localhost'))
    if os.getenv('IAC_ENVIRONMENT', 'local') != 'local' or not all(map(loopback, hosts)):
        raise ValueError('Authentication required outside local loopback. Configure Cognito before starting.')


def add_frontend(app: FastAPI, frontend: Path | None):
    if frontend is None:
        return
    app.mount("/assets", StaticFiles(directory=frontend / "assets"), name="frontend-assets")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(frontend / "index.html")


def create_admin_app(service: OperationsService, engine, frontend: Path | None, *, support, auth=None) -> FastAPI:
    """A separate application for its own port and domain. It shares storage, never routes, with the workspace."""
    app = create_api(origin=os.getenv('IAC_ADMIN_ALLOWED_ORIGIN'), token=os.getenv('IAC_API_TOKEN'), admin=True, auth=auth)
    app.add_middleware(TrustedHostMiddleware,
                       allowed_hosts=allowed_hosts('IAC_ADMIN_ALLOWED_HOSTS', '127.0.0.1,localhost,admin.localhost'))
    add_readiness_route(app, service)
    add_operations_routes(app, service)
    from .support import add_admin_support_routes
    add_admin_support_routes(app, support)
    add_integration_routes(app, engine)
    add_frontend(app, frontend)
    return app


def create_web_app(database: Path, frontend: Path | None, *, host='127.0.0.1', engine=None, admin_frontend: Path | None = None) -> FastAPI:
    """Build the workspace. Its admin counterpart is `app.state.admin`, served on another port by __main__."""
    for build in (frontend, admin_frontend):
        if build is not None and not ((build / "index.html").is_file() and (build / "assets").is_dir()):
            raise ValueError(f"Chưa tìm thấy bản build frontend trong {build}. Chạy npm run build trước.")

    trial = os.getenv("IAC_ENVIRONMENT") == "trial"
    if trial or os.getenv("IAC_ENVIRONMENT") in {"staging", "production"}:
        requires = "Trial requires " if trial else "Staging and production require "
        if trial and (any(os.getenv(key, "fixture") != "fixture" for key in
                          ("IAC_LLM_PROVIDER", "IAC_INTAKE_LLM_PROVIDER"))
                      or os.getenv("IAC_BEDROCK_GUARDRAIL_ID") or os.getenv("IAC_DEPLOYMENT_ENABLED", "0") != "0"):
            raise ValueError("Trial requires fixture providers and deployment disabled.")
        if os.getenv("IAC_AUTH_PROVIDER") != "cognito":
            raise ValueError(requires + "Cognito.")
        if os.getenv("IAC_MANAGED_POSTGRES") != "1" or not os.getenv("IAC_CONVERSATION_DATABASE_URL", "").strip():
            raise ValueError(requires + "managed PostgreSQL.")
        if not trial and os.getenv("IAC_LLM_PROVIDER") != "sagemaker":
            raise ValueError(requires + "an explicit SageMaker endpoint.")
        if os.getenv("IAC_ENGINE_MODE") != "http" or not os.getenv("IAC_ENGINE_TOKEN"):
            raise ValueError(requires + "an authenticated HTTP engine.")

    require_auth(host)
    # Provider configuration is local to this backend, never fetched from an engine.
    model, _guardrail = configured_providers()
    trace_client()  # Validate optional tracing configuration without a network request.
    engine = engine if engine is not None else configured_engine(database)
    from .assistant.repository import ConversationRepository
    from .assistant.routing import IntentRouter
    from .assistant.service import AssistantService
    from .assistant.tools import AssistantTools
    from .assistant.understanding import RequestUnderstanding
    from .assistant.routes import add_assistant_routes

    @asynccontextmanager
    async def lifespan(_app):
        try:
            yield
        finally:
            await run_in_threadpool(engine.close)
            await run_in_threadpool(flush_traces)

    app = create_api(lifespan=lifespan, origin=os.getenv('IAC_ALLOWED_ORIGIN'), token=os.getenv('IAC_API_TOKEN'))
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts('IAC_ALLOWED_HOSTS', '127.0.0.1,localhost'))
    app.state.engine = engine
    add_engine_routes(app, engine)
    add_resource_route(app, engine)
    if engine.mode == 'embedded':
        add_chat_route(app, engine.runs)
    conversation_url = os.getenv('IAC_CONVERSATION_DATABASE_URL', '').strip()
    managed_db = os.getenv("IAC_MANAGED_POSTGRES", "0") == "1"
    if managed_db and not conversation_url:
        raise ValueError("Managed PostgreSQL requires IAC_CONVERSATION_DATABASE_URL.")
    if conversation_url:
        from .assistant.postgres import PostgresConversationRepository
        repository = PostgresConversationRepository(conversation_url, initialize_schema=not managed_db and os.getenv('IAC_INITIALIZE_SCHEMA', '1') == '1',
                                                    require_tls=managed_db)
    else:
        repository = ConversationRepository(database)
    from .memory import UserMemory, add_memory_routes
    app.state.user_memory = UserMemory(repository)
    add_memory_routes(app, app.state.user_memory)
    from .support import Support, add_support_routes
    support = Support(repository)
    add_support_routes(app, support)
    # Bedrock proposes a plan only. Downstream decisions and edits stay deterministic.
    from .llm.bedrock import Bedrock
    planner = model if isinstance(model, Bedrock) else None
    router_model = None if planner else model
    app.state.assistant = AssistantService(repository, AssistantTools(engine), IntentRouter(router_model),
        memory=app.state.user_memory, understanding=RequestUnderstanding(router_model), planner=planner)
    add_assistant_routes(app, app.state.assistant)
    app.state.code_versions = CodeVersions(app.state.assistant, engine,
        version_store(Path(os.getenv('IAC_VERSION_DIRECTORY', str(database.parent / 'code-versions')))))
    app.state.assistant.on_completed = app.state.code_versions.capture_ready
    add_version_routes(app, app.state.code_versions)
    operations = OperationsService(app.state.assistant.repository, engine, model)
    add_readiness_route(app, operations)
    app.state.admin = create_admin_app(operations, engine, admin_frontend, support=support, auth=app.state.auth)
    add_frontend(app, frontend)
    if frontend is not None:
        @app.get("/home", include_in_schema=False)
        @app.get("/account", include_in_schema=False)
        @app.get("/c/{chat_path:path}", include_in_schema=False)
        def chat():
            return FileResponse(frontend / "index.html")

        @app.get('/unavailable.html', include_in_schema=False)
        def unavailable():
            return FileResponse(frontend / 'unavailable.html')

    return app
