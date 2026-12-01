"""Exercise conversation routes through the real shared HTTP policy and SQLite adapter."""

import json
import os
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import uvicorn

from iac_studio.web import create_web_app


class AssistantHTTPTests(unittest.TestCase):
    def test_auth_origin_swagger_replay_and_stale_conversation(self):
        with tempfile.TemporaryDirectory() as directory, socket.socket() as listener, patch.dict(os.environ, {
            'IAC_LLM_PROVIDER': 'fixture', 'IAC_VALIDATION': 'catalog', 'IAC_WORKFLOW': 'python',
            'IAC_API_TOKEN': 'test-only-token', 'IAC_ALLOWED_ORIGIN': 'http://localhost:5173',
        }, clear=True):
            listener.bind(('127.0.0.1', 0))
            base = f'http://127.0.0.1:{listener.getsockname()[1]}'
            app = create_web_app(Path(directory) / 'test.sqlite', None)
            server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level='warning'))
            thread = threading.Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
            thread.start()

            def call(path, body=None, headers=None):
                request = Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                  headers={'Content-Type': 'application/json', **(headers or {})})
                try:
                    response = urlopen(request, timeout=5)
                except HTTPError as error:
                    response = error
                with response:
                    return response.status, json.load(response)

            try:
                deadline = time.monotonic() + 5
                while not server.started and thread.is_alive() and time.monotonic() < deadline:
                    time.sleep(.01)
                self.assertTrue(server.started)
                path = '/api/v1/conversations'
                status, _ = call(path, {'text': 'S3 là gì?'})
                self.assertEqual(401, status)
                headers = {'Authorization': 'Bearer test-only-token', 'Origin': 'https://foreign.example'}
                status, _ = call(path, {'text': 'S3 là gì?'}, headers)
                self.assertEqual(403, status)
                headers.update(Origin='http://localhost:5173', **{'Idempotency-Key': 'http-create'})
                status, first = call(path, {'text': 'S3 là gì?'}, headers)
                self.assertEqual(200, status)
                self.assertIsNone(first['run'])
                status, replay = call(path, {'text': 'S3 là gì?'}, headers)
                self.assertEqual(first['conversation_id'], replay['conversation_id'])
                messages = path + '/' + first['conversation_id'] + '/messages'
                body = {'text': 'EC2 và ECS khác nhau thế nào?', 'context': [], 'expected_version': first['version']}
                headers['Idempotency-Key'] = 'http-message'
                status, latest = call(messages, body, headers)
                self.assertEqual(200, status)
                self.assertEqual(4, len(latest['messages']))
                _, replay = call(messages, body, headers)
                self.assertEqual(latest['messages'], replay['messages'])
                headers['Idempotency-Key'] = 'http-stale'
                status, stale = call(messages, body, headers)
                self.assertEqual(409, status)
                self.assertEqual('STALE_CONVERSATION', stale['error']['code'])
                _, schema = call('/openapi.json')
                create_schema = schema['paths'][path]['post']['requestBody']['content']['application/json']['schema']
                self.assertIn('text', create_schema['required'])
                message_schema = schema['paths']['/api/v1/conversations/{conversation_id}/messages']['post']
                self.assertIn('expected_version', message_schema['requestBody']['content']['application/json']['schema']['required'])
            finally:
                server.should_exit = True
                thread.join(timeout=5)
                self.assertFalse(thread.is_alive())


if __name__ == '__main__':
    unittest.main()
