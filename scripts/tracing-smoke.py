#!/usr/bin/env python3
"""Prove local Langfuse ingestion with fixture chat, HTTP engine and real MCP.

Refuses live model providers before sending any test prompt. Credentials stay local.
"""

import base64
import json
import os
from pathlib import Path
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import uuid

ADMIN = os.getenv('IAC_TEST_ADMIN_URL', 'http://127.0.0.1:8089').rstrip('/')
APP = os.getenv('IAC_TEST_APP_URL', 'http://127.0.0.1:8088')
LANGFUSE = os.getenv('IAC_TEST_LANGFUSE_URL', 'http://127.0.0.1:3000')


def call(path, body=None, *, base=APP):
    request = Request(base+path, data=json.dumps(body).encode() if body is not None else None,
        headers={'Content-Type': 'application/json', 'Idempotency-Key': uuid.uuid4().hex})
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def read_trace(identifier, credentials):
    auth = base64.b64encode((credentials['LANGFUSE_PUBLIC_KEY']+':'+credentials['LANGFUSE_SECRET_KEY']).encode()).decode()
    now = datetime.now(timezone.utc)
    query = urlencode({'traceId': identifier, 'fromStartTime': (now-timedelta(hours=1)).isoformat(),
                       'toStartTime': (now+timedelta(minutes=1)).isoformat(),
                       'limit': 100, 'fields': 'core,basic,io,metadata'})
    request = Request(LANGFUSE+'/api/public/v2/observations?'+query, headers={'Authorization': 'Basic '+auth})
    with urlopen(request, timeout=15) as response:
        observations = json.load(response)['data']
        return {'observations': observations}


def verify_trace(identifier, session, expected, credentials):
    deadline = time.monotonic()+90
    last_error = None
    while time.monotonic() < deadline:
        try:
            trace = read_trace(identifier, credentials)
            names = {item['name'] for item in trace.get('observations', [])}
            if expected <= names:
                assert all(item['sessionId'] == session for item in trace['observations'])
                ids = {item['id'] for item in trace['observations']}
                roots = [item for item in trace['observations'] if not item.get('parentObservationId')]
                assert len(roots) == 1 and roots[0]['name'] == 'assistant.turn'
                assert all(not item.get('parentObservationId') or item['parentObservationId'] in ids for item in trace['observations'])
                return trace
            last_error = 'Missing spans: '+str(sorted(expected-names))
        except Exception as error:
            last_error = type(error).__name__
        time.sleep(1)
    raise AssertionError('Langfuse trace not verified: '+str(last_error))


def main():
    credentials = json.loads((Path(__file__).resolve().parents[1]/'backend/.env.observability.json').read_text())
    operations = call('/api/v1/operations', base=ADMIN)
    assert operations['app']['provider'] == 'fixture', 'Refusing to send smoke prompts to a live app model.'
    assert operations['engine']['report']['provider'] == 'fixture', 'Refusing to invoke a live engine model.'
    assert operations['engine']['report']['langfuse']['configured']
    state = call('/api/v1/conversations', {'text': 'Create a private S3 bucket with versioning in Tokyo.'})
    session = state['conversation_id']
    path = '/api/v1/conversations/'+session
    deadline = time.monotonic()+90
    while time.monotonic() < deadline:
        state = call(path)
        if state.get('run') and state['run']['status'] in {'SUCCEEDED', 'FAILED', 'WAITING_FOR_INPUT'}: break
        time.sleep(.2)
    assert state['run']['status'] == 'SUCCEEDED'
    first_id = state['routes'][-1]['trace_id']
    expected = {'assistant.turn', 'understanding', 'state.update', 'router.decision',
                'tool.engine.generate', 'engine.request', 'engine.run', 'workflow.plan',
                'workflow.write_and_check', 'workflow.review', 'mcp.call'}
    first = verify_trace(first_id, session, expected, credentials)
    state = call(path+'/messages', {'text': 'What is S3?', 'context': [], 'expected_version': state['version']})
    second_id = state['routes'][-1]['trace_id']
    assert first_id != second_id
    second = verify_trace(second_id, session, {'assistant.turn', 'understanding', 'state.update', 'router.decision'}, credentials)
    assert 'tool.engine.generate' not in {item['name'] for item in second['observations']}
    payload = json.dumps([first, second])
    for name in ['LANGFUSE_SECRET_KEY', 'LF_ADMIN_PASSWORD', 'LF_DATABASE_PASSWORD']:
        assert credentials[name] not in payload
    result = {'session_id': session, 'run_id': state['run']['run_id'], 'trace_ids': [first_id, second_id],
              'observations': [len(first['observations']), len(second['observations'])],
              'parent_tree_verified': True, 'app_url': APP,
              'verified_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    directory = Path(__file__).resolve().parents[1]/'.iac-agent'
    directory.mkdir(exist_ok=True)
    (directory/'tracing-smoke.json').write_text(json.dumps(result, indent=2))
    print('PASS: Langfuse received generation and advice traces, linked to one chat session.')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
