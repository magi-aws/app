"""Conversation HTTP adapter; shared API origin/token policy applies."""

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool

from ..contracts import RequestError
from ..http import RunID, error_response, read_submission
from .text import language


CONTEXT_SCHEMA = {'type': 'array', 'maxItems': 3, 'items': {
    'type': 'object', 'additionalProperties': False, 'required': ['kind', 'id'],
    'properties': {'kind': {'enum': ['resource', 'terraform', 'check']},
                   'id': {'type': 'string', 'minLength': 1, 'maxLength': 160}}}}


def _body_schema(message=False):
    properties = {'text': {'type': 'string', 'minLength': 1, 'maxLength': 8000}, 'context': CONTEXT_SCHEMA}
    properties['answers'] = {'type': 'array', 'items': {'type': 'object', 'additionalProperties': False,
        'required': ['field', 'ids', 'custom', 'chosen_by_magi'], 'properties': {
            'field': {'type': 'string'}, 'ids': {'type': 'array', 'items': {'type': 'string'}},
            'custom': {'type': 'string'}, 'chosen_by_magi': {'type': 'boolean'}}}}
    if message:
        properties['expected_version'] = {'type': 'integer', 'minimum': 1}
    else:
        properties['run_id'] = {'type': 'string', 'pattern': '^[0-9a-f]{32}$',
                                'description': 'Optional existing run to adopt without restarting it.'}
    schema = {'type': 'object', 'additionalProperties': False, 'properties': properties,
              'required': ['text', 'context', 'expected_version'] if message else ['text']}
    return {'requestBody': {'required': True, 'content': {'application/json': {'schema': schema}}},
            'parameters': [{'in': 'header', 'name': 'Idempotency-Key', 'required': False,
                            'schema': {'type': 'string', 'minLength': 1, 'maxLength': 128}}]}


async def _submit(request, action, *args):
    body, key = await read_submission(request)
    ui_language = 'vi' if request.headers.get('accept-language', '').lower().startswith('vi') else 'en'
    try:
        return await run_in_threadpool(action, *args, body, key, ui_language=ui_language)
    except RequestError as error:
        # Rejected input never becomes a saved turn.
        if error.code not in ('INPUT_BLOCKED', 'INVALID_INPUT') or not isinstance(body.get('text'), str):
            raise
        lang = language(body['text'], ui_language)
        message = str(error)
        if lang == 'vi':
            message = ('Trong tin nhắn có mật khẩu hoặc khoá bí mật. Bạn xoá đi rồi gửi lại nhé.' if error.code == 'INPUT_BLOCKED'
                       else 'Tin nhắn đang trống hoặc quá dài.')
        response = error_response(error.status, error.code, message)
        response.headers['Content-Language'] = lang
        return response


def add_assistant_routes(app: FastAPI, service):
    @app.get('/api/v1/conversations', tags=['Assistant'])
    def list_conversations(cursor: str | None = None):
        return service.repository.list_owned(cursor, paged=True)

    @app.post('/api/v1/conversations', tags=['Assistant'], openapi_extra=_body_schema())
    async def create_conversation(request: Request):
        return await _submit(request, service.create)

    @app.get('/api/v1/conversations/{conversation_id}', tags=['Assistant'])
    def get_conversation(conversation_id: RunID):
        return service.get(conversation_id)

    @app.post('/api/v1/conversations/{conversation_id}/title', tags=['Assistant'])
    async def rename_conversation(conversation_id: RunID, request: Request):
        body, _key = await read_submission(request)
        title = body.get('title')
        title = ' '.join(title.split()) if isinstance(title, str) else ''
        if set(body) != {'title'} or not 1 <= len(title) <= 80:
            raise RequestError(400, 'INVALID_TITLE', 'Use a chat name from 1 to 80 characters.')
        await run_in_threadpool(service.repository.rename, conversation_id, title)
        return {'title': title}

    @app.post('/api/v1/conversations/{conversation_id}/messages', tags=['Assistant'], openapi_extra=_body_schema(True))
    async def send_message(conversation_id: RunID, request: Request):
        return await _submit(request, service.message, conversation_id)
