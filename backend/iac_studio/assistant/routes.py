"""Conversation HTTP adapter; shared API origin/token policy applies."""

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool

from ..http import RunID, read_submission


CONTEXT_SCHEMA = {'type': 'array', 'maxItems': 3, 'items': {
    'type': 'object', 'additionalProperties': False, 'required': ['kind', 'id'],
    'properties': {'kind': {'enum': ['resource', 'terraform', 'check']},
                   'id': {'type': 'string', 'minLength': 1, 'maxLength': 160}}}}


def _body_schema(message=False):
    properties = {'text': {'type': 'string', 'minLength': 1, 'maxLength': 8000}, 'context': CONTEXT_SCHEMA}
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


def add_assistant_routes(app: FastAPI, service):
    @app.get('/api/v1/conversations', tags=['Assistant'])
    def list_conversations():
        return {'conversations': service.repository.list_owned()}

    @app.post('/api/v1/conversations', tags=['Assistant'], openapi_extra=_body_schema())
    async def create_conversation(request: Request):
        body, key = await read_submission(request)
        return await run_in_threadpool(service.create, body, key)

    @app.get('/api/v1/conversations/{conversation_id}', tags=['Assistant'])
    def get_conversation(conversation_id: RunID):
        return service.get(conversation_id)

    @app.post('/api/v1/conversations/{conversation_id}/messages', tags=['Assistant'], openapi_extra=_body_schema(True))
    async def send_message(conversation_id: RunID, request: Request):
        body, key = await read_submission(request)
        return await run_in_threadpool(service.message, conversation_id, body, key)
