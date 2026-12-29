#!/usr/bin/env python3
"""Smoke-test separate app/engine Compose stacks without billable model calls."""
import json
import os
import time
from urllib.request import Request, urlopen
import uuid

ADMIN = os.getenv('IAC_TEST_ADMIN_URL', 'http://127.0.0.1:8089').rstrip('/')
BASE = os.getenv('IAC_TEST_APP_URL', 'http://127.0.0.1:8088').rstrip('/')


def call(path, body=None, key=None, binary=False, *, base=BASE):
    headers = {'Content-Type': 'application/json', 'Origin': base}
    token = os.getenv('IAC_TEST_ADMIN_TOKEN' if base == ADMIN else 'IAC_TEST_APP_TOKEN')
    if token:
        headers['Authorization'] = 'Bearer ' + token
    if key:
        headers['Idempotency-Key'] = key
    request = Request(base + path, data=json.dumps(body).encode() if body is not None else None, headers=headers)
    with urlopen(request, timeout=30) as response:
        data = response.read()
        return data if binary else json.loads(data)


def main():
    assert call('/healthz')['status'] == 'ok'
    assert call('/api/v1/ready')['status'] == 'ready'
    operations = call('/api/v1/operations', base=ADMIN)
    assert operations['app']['provider'] == 'fixture', 'Refusing paid app model calls.'
    assert operations['engine']['mode'] == 'http', 'Connect the standalone engine first.'
    assert operations['engine']['report']['provider'] == 'fixture', 'Refusing paid engine model calls.'
    checks = call('/api/v1/integrations/mcp', base=ADMIN)['checks']
    assert all(item['status'] == 'up' for item in checks if item['id'] in {'terraform', 'aws-api'}), checks
    key = 'compose-smoke-' + uuid.uuid4().hex
    body = {'text': 'Create a private S3 bucket with versioning in Singapore.'}
    value = call('/api/v1/conversations', body, key)
    identifier = value['conversation_id']
    replay = call('/api/v1/conversations', body, key)
    assert replay['conversation_id'] == identifier
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        value = call('/api/v1/conversations/' + identifier)
        if value.get('run') and value['run']['status'] in {'SUCCEEDED', 'FAILED', 'WAITING_FOR_INPUT'}:
            break
        time.sleep(.3)
    assert value['run']['status'] == 'SUCCEEDED', value
    assert len(value['run_ids']) == 1, value['run_ids']
    assert value['action_receipt']['status'] == 'accepted'
    assert value['requirement_ledger']['verification'] == 'NOT_EVALUATED'
    run = value['run']
    source = call(run['artifacts']['main.tf'], binary=True).decode()
    assert 'aws_s3_bucket_versioning' in source and 'ap-southeast-1' in source
    assert call(run['artifacts']['terraform.zip'], binary=True).startswith(b'PK')
    versions = call('/api/v1/conversations/' + identifier + '/versions')
    assert versions['versions'], 'Git history was not captured.'
    references = call(run['artifacts']['knowledge.json'], binary=True)
    knowledge = json.loads(references)
    assert any(item['source'] == 'terraform' for item in knowledge['sources']), knowledge
    assert run['execution']['checkpoint_stage'] == 'end'
    assert run['execution']['budget']['used']['tool_calls'] >= 1
    print(json.dumps({'result': 'PASS', 'url': BASE, 'conversation_id': identifier,
                      'run_id': run['run_id'], 'mcp': checks, 'budget': run['execution']['budget'],
                      'verified': ['frontend proxy', 'HTTP engine', 'idempotency', 'MCP retrieval',
                                   'Terraform source', 'ZIP download', 'Git history', 'receipt', 'checkpoint']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
