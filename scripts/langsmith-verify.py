#!/usr/bin/env python3
"""Read back a fixture generation trace from LangSmith; never print credentials."""
import argparse
import json
import time
from urllib.request import Request, build_opener, HTTPRedirectHandler

from dotenv import dotenv_values

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args):
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env', default='.env.compose')
    parser.add_argument('--conversation', required=True)
    arguments = parser.parse_args()
    spec = spec_from_file_location('compose_smoke', Path(__file__).with_name('compose-smoke.py'))
    smoke = module_from_spec(spec)
    spec.loader.exec_module(smoke)
    state = smoke.call('/api/v1/conversations/' + arguments.conversation)
    assert state['run']['status'] == 'SUCCEEDED', 'Verify a completed fixture generation.'
    trace_id = next(route['trace_id'] for route in reversed(state['routes']) if route['action'] == 'generate')
    values = dotenv_values(arguments.env)
    base = values.get('LANGSMITH_ENDPOINT', 'https://api.smith.langchain.com').rstrip('/')
    assert base.startswith('https://'), 'Cloud verification requires HTTPS.'
    headers = {'x-api-key': values['LANGSMITH_API_KEY'], 'Content-Type': 'application/json'}
    if values.get('LANGSMITH_WORKSPACE_ID'):
        headers['X-Tenant-Id'] = values['LANGSMITH_WORKSPACE_ID']
    opener = build_opener(NoRedirect())

    def cloud(path, body=None):
        request = Request(base + path, headers=headers,
                          data=json.dumps(body).encode() if body is not None else None)
        with opener.open(request, timeout=15) as response:
            return json.load(response)

    from urllib.parse import urlencode
    if values.get('LANGSMITH_AGENT_ID'):
        query = urlencode({'kind': 'AGENT', 'id': values['LANGSMITH_AGENT_ID'],
                           'environment': values['LANGSMITH_AGENT_ENVIRONMENT'].upper()})
        project = cloud('/api/v1/sessions/resolutions?' + query)['session_id']
    else:
        projects = cloud('/api/v1/sessions?' + urlencode({'name': values['LANGSMITH_PROJECT']}))
        project = next(item['id'] for item in projects if item['name'] == values['LANGSMITH_PROJECT'])
    required = {'assistant.turn', 'understanding', 'router.decision', 'engine.request',
                'engine.run', 'workflow.plan', 'workflow.review', 'workflow.publish', 'mcp.call'}
    deadline = time.monotonic() + 90
    spans = []
    while time.monotonic() < deadline:
        result = cloud('/api/v2/runs/query', {'project_ids': [project], 'page_size': 1000,
            'filter': 'eq(thread_id, ' + json.dumps(arguments.conversation) + ')',
            'selects': ['ID', 'NAME', 'PARENT_RUN_IDS', 'TRACE_ID', 'THREAD_ID', 'METADATA']})
        spans = [item for item in result['items'] if item.get('metadata', {}).get('OTEL_TRACE_ID') == trace_id]
        if required <= {item['name'] for item in spans}:
            break
        time.sleep(2)
    assert required <= {item['name'] for item in spans}, 'Cloud trace is missing required operations.'
    roots = [item for item in spans if not item.get('parent_run_ids')]
    assert len(roots) == 1 and roots[0]['name'] == 'assistant.turn', 'Expected one chat root.'
    ids = {item['id'] for item in spans}
    for span in spans:
        assert span['thread_id'] == arguments.conversation
        assert span['trace_id'] == roots[0]['trace_id']
        assert set(span.get('parent_run_ids', [])) <= ids, 'Missing parent in cloud trace.'
    instances = {item['metadata'].get('otel.resource.service.instance.id') for item in spans}
    assert len(instances - {None}) >= 2, 'Expected independently running app and engine.'
    print(json.dumps({'result': 'PASS', 'provider': 'langsmith', 'conversation_id': arguments.conversation,
        'otel_trace_id': trace_id, 'cloud_trace_id': roots[0]['trace_id'], 'span_count': len(spans),
        'service_instances': len(instances), 'verified': ['cloud readback', 'single root', 'parent tree',
            'shared thread', 'HTTP engine', 'MCP children']}))


if __name__ == '__main__':
    main()
