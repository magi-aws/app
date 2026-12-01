"""App-owned HTTP policy and bounded JSON submissions; no engine dependencies."""

import hmac
import json
from typing import Annotated

from fastapi import Depends, FastAPI, Path, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.security import HTTPBearer
from starlette.exceptions import HTTPException

from .contracts import RequestError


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
        if type(body) is not dict:
            raise ValueError
    except (ValueError, UnicodeError, RecursionError):
        raise RequestError(400, 'INVALID_JSON', 'Send a valid JSON object within the request limit.') from None
    return body, key


def create_api(*, lifespan, origin=None, token=None):
    app = FastAPI(title='MAGI-AWS Application API', version='0.1.0', lifespan=lifespan,
                  redirect_slashes=False,
                  dependencies=[Depends(HTTPBearer(auto_error=False))] if token else [])
    authorization = f'Bearer {token}'.encode() if token else None
    public = {'/healthz', app.docs_url, app.redoc_url, app.openapi_url, app.swagger_ui_oauth2_redirect_url}

    @app.middleware('http')
    async def policy(request: Request, call_next):
        incoming = request.headers.get('Origin')
        allowed = origin if incoming == origin else None
        same_origin = incoming == f'{request.url.scheme}://{request.url.netloc}'
        if request.method == 'OPTIONS':
            response = (Response(status_code=204, headers={
                'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
                'Access-Control-Allow-Headers': 'Authorization, Content-Type, Idempotency-Key',
            }) if allowed else error_response(403, 'ORIGIN_NOT_ALLOWED'))
        elif request.method == 'GET' and request.url.path in public:
            response = await call_next(request)
        elif incoming and not (allowed or same_origin):
            response = error_response(403, 'ORIGIN_NOT_ALLOWED', 'Origin is not allowed.')
        elif authorization and not hmac.compare_digest(request.headers.get('Authorization', '').encode(), authorization):
            response = error_response(401, 'UNAUTHORIZED', 'A valid Bearer token is required.')
        else:
            response = await call_next(request)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        if allowed:
            response.headers['Access-Control-Allow-Origin'] = allowed
            response.headers['Vary'] = 'Origin'
        return response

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
