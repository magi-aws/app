"""App-owned HTTP policy and bounded JSON submissions; no engine dependencies."""

import hmac
import logging
import json
import os
import uuid
from collections import deque
from time import monotonic, time
from typing import Annotated

from fastapi import Depends, FastAPI, Path, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.security import HTTPBearer
from starlette.exceptions import HTTPException

from .contracts import RequestError
from .identity import Actor, configured_auth, current_actor


MAX_BODY_BYTES = 40_000
RunID = Annotated[str, Path(pattern=r'^[0-9a-f]{32}$')]
ArtifactName = Annotated[str, Path(pattern=r'^[A-Za-z0-9_.-]{1,80}$')]


def error_response(status, code, message=None):
    return JSONResponse({'error': {'code': code, **({'message': message} if message else {})}}, status_code=status)


async def read_submission(request: Request, *, maximum=MAX_BODY_BYTES):
    key = request.headers.get('Idempotency-Key')
    if key is not None and not 1 <= len(key.strip()) <= 128:
        raise RequestError(400, 'INVALID_IDEMPOTENCY_KEY', 'Use an Idempotency-Key from 1 to 128 characters.')
    if request.headers.get('Content-Type', '').split(';', 1)[0].strip().lower() != 'application/json':
        raise RequestError(415, 'INVALID_CONTENT_TYPE', 'Send Content-Type: application/json.')
    try:
        length = int(request.headers.get('Content-Length', '0'))
        if not 1 <= length <= maximum:
            raise ValueError
        payload = bytearray()
        async for chunk in request.stream():
            payload.extend(chunk)
            if len(payload) > maximum:
                raise ValueError
        if len(payload) != length:
            raise ValueError
        body = json.loads(payload)
        # Reject isolated surrogate escapes before they reach storage or responses.
        json.dumps(body, ensure_ascii=False, allow_nan=False).encode()
        if type(body) is not dict:
            raise ValueError
    except (ValueError, UnicodeError, RecursionError):
        raise RequestError(400, 'INVALID_JSON', 'Send a valid JSON object within the request limit.') from None
    return body, key


def create_api(*, lifespan=None, origin=None, token=None, admin=False, auth=None):
    """One HTTP policy, two applications: the workspace, and the admin app where every API call needs the admin role."""
    auth = auth or configured_auth()
    admin_token = os.getenv('IAC_ADMIN_API_TOKEN')
    if admin_token and token and hmac.compare_digest(admin_token, token):
        raise ValueError('IAC_ADMIN_API_TOKEN must differ from IAC_API_TOKEN.')
    app = FastAPI(title='MAGI Admin API' if admin else 'MAGI Application API', version='0.1.0', lifespan=lifespan,
                  redirect_slashes=False,
                  dependencies=[Depends(HTTPBearer(auto_error=False))] if token or admin_token or auth else [])
    authorization = f'Bearer {token}'.encode() if token else None
    admin_authorization = f'Bearer {admin_token}'.encode() if admin_token else None
    maintenance = os.getenv('IAC_MAINTENANCE_MODE', '0') == '1'
    public = {'/healthz', app.docs_url, app.redoc_url, app.openapi_url, app.swagger_ui_oauth2_redirect_url}

    app.state.auth = auth
    attempts = {}
    pending = {}

    def count_running():
        from .assistant.tools import RUNNING
        running = 0
        for identifier in set(app.state.assistant.repository.active_candidates()):
            try:
                running += app.state.engine.get_run(identifier)['status'] in RUNNING
            except RequestError as error:
                if error.status != 404:
                    raise
        return running

    def throttle(request, actor):
        now = monotonic()
        address = request.client.host if request.client else 'unknown'
        limits = [(('address', address), 120)]
        if actor.id:
            limits.append((('user', actor.id), 30))
        for key, maximum in limits:
            window = attempts.setdefault(key, deque())
            while window and window[0] <= now - 60:
                window.popleft()
            if len(window) >= maximum:
                raise RequestError(429, 'RATE_LIMIT', 'Too many requests. Try again in a minute.')
            window.append(now)
        if len(attempts) > 1024:
            for key in list(attempts):
                if attempts[key][-1] <= now - 60:
                    del attempts[key]

    @app.get('/api/v1/auth/config', tags=['Authentication'])
    def auth_configuration():
        return auth.configuration() if auth else {'provider': 'disabled'}

    @app.middleware('http')
    async def policy(request: Request, call_next):
        # Reject oversized bodies even on endpoints that do not parse JSON.
        length = request.headers.get('content-length', '0')
        if not length.isdecimal() or len(length) > 10 or int(length) > 10 * 1024 * 1024:
            return JSONResponse({'error': {'code': 'BODY_TOO_LARGE'}}, status_code=413)
        if 'transfer-encoding' in request.headers:
            return JSONResponse({'error': {'code': 'LENGTH_REQUIRED'}}, status_code=411)
        request_id = uuid.uuid4().hex
        request.state.request_id = request_id
        incoming_auth = request.headers.get('Authorization', '').encode()
        is_admin = bool(admin_authorization and hmac.compare_digest(incoming_auth, admin_authorization))
        valid_user = bool(authorization and hmac.compare_digest(incoming_auth, authorization))
        incoming = request.headers.get('Origin')
        allowed = origin if incoming == origin else None
        same_origin = incoming == f'{request.url.scheme}://{request.url.netloc}'
        path = request.url.path
        is_public = request.method == 'GET' and (path in public or path in {'/', '/home', '/account', '/unavailable.html', '/api/v1/auth/config'} or path.startswith(('/assets/', '/c/')))
        actor = Actor(None, 'admin' if is_admin or not (authorization or admin_authorization or auth) else 'user')
        response = None
        if request.method == 'OPTIONS':
            response = (Response(status_code=204, headers={
                'Access-Control-Allow-Methods': 'GET, POST, DELETE, OPTIONS',
                'Access-Control-Allow-Headers': 'Authorization, Content-Type, Idempotency-Key',
            }) if allowed else error_response(403, 'ORIGIN_NOT_ALLOWED'))
        elif incoming and not (allowed or same_origin):
            response = error_response(403, 'ORIGIN_NOT_ALLOWED', 'Origin is not allowed.')
        elif not is_public:
            if auth:
                # Configured identity mode never falls back to an anonymous/dev actor or API token.
                try:
                    value = request.headers.get('Authorization', '')
                    actor = await run_in_threadpool(auth.authenticate, value[7:] if value.startswith('Bearer ') else '')
                except RequestError as error:
                    response = error_response(error.status, error.code, str(error))
            elif (authorization or admin_authorization) and not (is_admin or valid_user):
                response = error_response(401, 'UNAUTHORIZED', 'A valid Bearer token is required.')
        request.state.role = actor.role
        request.state.user_id = actor.id
        reserved = False
        context = current_actor.set(actor)
        try:
            if response is None:
                # Readiness only tells a signed-in member that this app is not for them.
                if admin and not is_public and path != '/api/v1/ready' and actor.role != 'admin':
                    response = error_response(403, 'ADMIN_REQUIRED', 'This view is available to workspace administrators.')
                elif maintenance and request.method != 'GET' and path.startswith('/api/'):
                    response = error_response(503, 'MAINTENANCE_MODE')
                    response.headers['Retry-After'] = '30'
                else:
                    try:
                        if request.method == 'POST' and (path in {'/api/v1/conversations', '/api/v1/runs'}
                                                         or path.endswith(('/messages', '/chat', '/answers'))):
                            throttle(request, actor)
                        if actor.id and not admin:
                            repository = request.app.state.assistant.repository
                            parts = path.strip('/').split('/')
                            if len(parts) >= 4 and parts[:3] == ['api', 'v1', 'conversations']:
                                await run_in_threadpool(repository.get, parts[3])
                            elif len(parts) >= 4 and parts[:3] in [['api', 'v1', 'runs'], ['api', 'v1', 'projects']]:
                                await run_in_threadpool(repository.authorize_engine, parts[2], parts[3])
                            elif request.method != 'GET' and path in {'/api/v1/runs', '/api/v1/projects'}:
                                raise RequestError(403, 'ASSISTANT_REQUIRED', 'Create infrastructure through a conversation.')
                            if request.method == 'POST' and (path == '/api/v1/conversations'
                                                             or path.endswith(('/messages', '/answers'))):
                                pending[actor.id] = pending.get(actor.id, 0) + 1
                                reserved = True
                                slots = 2 - pending[actor.id]
                                if slots < 0 or await run_in_threadpool(count_running) > slots:
                                    raise RequestError(429, 'RUN_LIMIT', 'Wait for a run to finish.')
                        response = await call_next(request)
                    except RequestError as error:
                        response = error_response(error.status, error.code, str(error))
                    except Exception as error:
                        # Driver and upstream exceptions can contain credentials or submitted text.
                        logging.getLogger(__name__).error('Request %s failed (%s)', request_id, type(error).__name__)
                        response = error_response(500, 'INTERNAL_ERROR')
        finally:
            if reserved:
                pending[actor.id] -= 1
                if not pending[actor.id]:
                    del pending[actor.id]
            current_actor.reset(context)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Request-ID'] = request_id
        response.headers['X-Content-Type-Options'] = 'nosniff'
        # Standalone fallback must work even when the assets server is down.
        fallback = "'sha256-GcNIdz/cf7+7kpnf7N8PRib7RcWqIblPD7aFNblZSVQ=' 'sha256-+zDBW8YWaoEWPH23Rq0UAsb2G0HIIdkva7ZpndIge9w='" if path == '/unavailable.html' else ''
        viewer = path == '/assets/drawio/viewer.html'
        response.headers['Content-Security-Policy'] = (
            f"default-src 'self'; script-src 'self' {fallback}; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; font-src 'self' data:; object-src 'none'; base-uri 'none'; "
            "form-action 'none'; connect-src 'self' https:; frame-ancestors " + ("'self'" if viewer else "'none'"))
        if request.url.scheme == 'https':
            response.headers['Strict-Transport-Security'] = 'max-age=31536000'
        if allowed:
            response.headers['Access-Control-Allow-Origin'] = allowed
            response.headers['Vary'] = 'Origin'
        return response

    if os.getenv("IAC_CLOUDWATCH_EMF") == "1":
        environment = os.getenv("IAC_ENVIRONMENT", "local")

        @app.middleware("http")
        async def metrics(request, call_next):
            if not request.url.path.startswith("/api/"):
                return await call_next(request)
            start = monotonic()
            status = 500
            try:
                response = await call_next(request)
                status = response.status_code
                return response
            finally:
                # Fixed dimensions only. Never include paths, IDs, credentials or request bodies.
                print(json.dumps({"_aws": {"Timestamp": int(time() * 1000), "CloudWatchMetrics": [
                    {"Namespace": "MAGI/Application", "Dimensions": [["Environment"]], "Metrics": [
                        {"Name": "ResponseLatency", "Unit": "Milliseconds"}, {"Name": "ServerErrors", "Unit": "Count"},
                        {"Name": "Requests", "Unit": "Count"}]}]},
                    "Environment": environment, "ResponseLatency": round((monotonic() - start) * 1000),
                    "ServerErrors": int(status >= 500), "Requests": 1}), flush=True)

    @app.exception_handler(RequestError)
    async def request_error(_request, error):
        return error_response(error.status, error.code, str(error))

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request, _error):
        return error_response(404, 'ROUTE_NOT_FOUND', 'Endpoint is unavailable.')

    @app.exception_handler(HTTPException)
    async def routing_error(request, error):
        if error.status_code == 405 and request.url.path != '/healthz':
            return error_response(405, 'METHOD_NOT_ALLOWED', 'Method is not supported.')
        if error.status_code in {404, 405}:
            return error_response(404, 'ROUTE_NOT_FOUND', 'Endpoint is unavailable.')
        return await http_exception_handler(request, error)

    @app.get('/healthz')
    def health():
        return {'status': 'ok'}

    return app
