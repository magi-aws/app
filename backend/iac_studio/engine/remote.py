"""HTTP engine adapter: bounded calls to public endpoints, separate service credentials."""

import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from ..contracts import RequestError
from ..tracing import headers as trace_headers
from ..tracing import observe


MAX_RESPONSE_BYTES = 16 * 1024 * 1024
CONTEXT_ARTIFACTS = {'main.tf', 'main.tf.json', 'graph.json', 'manifest.json', 'README.md', 'template.yaml'}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # A redirect must not send the engine service token to another endpoint.
        return None


class HttpEngine:
    mode = 'http'

    def __init__(self, url: str, *, token=None, timeout=15):
        parsed = urlsplit(url)
        if (parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username
                or parsed.password or parsed.query or parsed.fragment or parsed.path not in {'', '/'}):
            raise ValueError('IAC_ENGINE_URL must be an HTTP(S) origin, for example http://127.0.0.1:8001.')
        if not 1 <= timeout <= 60:
            raise ValueError('IAC_ENGINE_TIMEOUT must be between 1 and 60 seconds.')
        self.url, self.token, self.timeout = url.rstrip('/'), token, timeout
        self.opener = build_opener(NoRedirect())

    def _request(self, method, path, body=None, key=None, *, raw=False, timeout=None, limit=MAX_RESPONSE_BYTES):
        headers = {'Accept': 'application/json'}
        headers.update(trace_headers())
        if self.token:
            headers['Authorization'] = f'Bearer {self.token}'
        if key:
            headers['Idempotency-Key'] = key
        if body is not None:
            headers['Content-Type'] = 'application/zip' if isinstance(body, bytes) else 'application/json'
        data = body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else None
        request = Request(self.url + path, data=data, headers=headers, method=method)
        try:
            with self.opener.open(request, timeout=self.timeout if timeout is None else timeout) as response:
                payload = response.read(limit + 1)
                media_type = response.headers.get_content_type()
        except HTTPError as error:
            # Preserve documented client errors, but never reflect upstream bodies,
            # stack traces, auth failures or service credentials to the browser.
            with error:
                if error.code == 503:
                    try:
                        detail = json.loads(error.read(40_001)).get('error', {})
                        if detail.get('code') == 'DEPLOYMENT_DISABLED':
                            raise RequestError(503, 'DEPLOYMENT_DISABLED',
                                               'AWS deployment is disabled on the connected engine.') from None
                    except (ValueError, AttributeError, TypeError):
                        pass
                if 400 <= error.code < 500 and error.code not in {401, 403, 408, 429}:
                    try:
                        detail = json.loads(error.read(40_001)).get('error', {})
                        code = detail.get('code')
                        if isinstance(code, str) and re.fullmatch(r'[A-Z][A-Z0-9_]{0,79}', code):
                            raise RequestError(error.code, code, 'The engine rejected this request.') from None
                    except (ValueError, AttributeError, TypeError):
                        pass
                raise RequestError(502, 'ENGINE_UNAVAILABLE', 'The generation engine could not complete this request.') from None
        except (OSError, URLError):
            raise RequestError(503, 'ENGINE_UNAVAILABLE', 'The generation engine is unavailable. Try again later.') from None
        if len(payload) > limit:
            raise RequestError(502, 'ENGINE_RESPONSE_INVALID', 'The engine response exceeds the size limit.')
        if raw:
            return payload, media_type
        try:
            value = json.loads(payload)
            if not isinstance(value, dict):
                raise ValueError
            return value
        except (ValueError, UnicodeError):
            raise RequestError(502, 'ENGINE_RESPONSE_INVALID', 'The engine returned an invalid response.') from None

    def observability(self):
        report = self._request('GET', '/api/v1/observability', timeout=min(self.timeout, 3), limit=65536)
        fields = ('provider', 'validation', 'workflow', 'storage', 'jobs')
        if (any(not isinstance(report.get(field), str) for field in fields)
                or any(not isinstance(report.get(field), dict)
                       or type(report[field].get('configured')) is not bool for field in ('langfuse', 'metrics'))):
            raise RequestError(502, 'ENGINE_RESPONSE_INVALID', 'The engine returned invalid status metadata.')
        # Only expose documented operational fields, never arbitrary upstream data.
        tracing = report.get('tracing')
        if tracing is not None and (not isinstance(tracing, dict)
                or tracing.get('provider') not in {'disabled', 'langfuse', 'langsmith'}
                or type(tracing.get('configured')) is not bool):
            raise RequestError(502, 'ENGINE_RESPONSE_INVALID', 'The engine returned invalid tracing metadata.')
        return {**{field: report[field] for field in fields},
                **({'tracing': {'provider': tracing['provider'], 'configured': tracing['configured'],
                              'coverage': 'agents-models-tools', 'delivery_verified': False}} if tracing else {}),
                'langfuse': {'configured': report['langfuse']['configured'], 'coverage': report['langfuse'].get('coverage', 'run-summary')
                             if report['langfuse'].get('coverage') in {'run-summary', 'agents-models-tools'} else 'run-summary',
                             'delivery_verified': False},
                'metrics': {'configured': report['metrics']['configured']}}

    def knowledge_status(self):
        value = self._request('GET', '/api/v1/knowledge/status', timeout=max(self.timeout, 15), limit=65536)
        if not isinstance(value.get('checks'), list) or len(value['checks']) > 3:
            raise RequestError(502, 'ENGINE_RESPONSE_INVALID', 'The engine returned invalid MCP status.')
        return value

    def aws_page(self, key):
        value = self._request('GET', '/api/v1/knowledge/pages/' + quote(key), timeout=max(self.timeout, 8), limit=4096)
        row = value.get('source')
        return row if isinstance(row, dict) and isinstance(row.get('title'), str) and str(
            row.get('url', '')).startswith('https://docs.aws.amazon.com/') else None

    def aws_identity(self):
        return self._request('GET', '/api/v1/knowledge/aws-identity', timeout=max(self.timeout, 15), limit=65536)

    def delete_run(self, identifier):
        return self._request('DELETE', f'/internal/runs/{identifier}')

    def prepare_design(self, body):
        return self._request("POST", "/api/v1/designs", body)

    def create_run(self, body, key=None):
        return self._request('POST', '/api/v1/runs', body, key)

    def create_receipt(self, key):
        value = self._request('GET', '/api/v1/run-commands/' + quote(key, safe=''))
        if (value.get('action') != 'generate' or value.get('status') != 'accepted'
                or not re.fullmatch('[0-9a-f]{32}', str(value.get('run_id', '')))
                or not re.fullmatch('[0-9a-f]{64}', str(value.get('request_sha256', '')))):
            raise RequestError(502, 'ENGINE_RESPONSE_INVALID', 'Invalid generation receipt.')
        return value

    def get_run(self, identifier):
        run = self._request('GET', f'/api/v1/runs/{identifier}')
        if (run.get('run_id') != identifier or type(run.get('run_version')) is not int
                or not isinstance(run.get('messages'), list) or not run['messages']
                or run.get('status') not in {'RECEIVED', 'REQUIREMENTS', 'WAITING_FOR_INPUT', 'DESIGN',
                    'GENERATING', 'WAITING_TERRAFORM', 'VALIDATING', 'REPAIRING', 'FINALIZING', 'SUCCEEDED', 'FAILED'}):
            raise RequestError(502, 'ENGINE_RESPONSE_INVALID', 'The engine returned an invalid run.')
        files = {}
        artifacts = run.get('artifacts', {})
        if not isinstance(artifacts, dict) or any(not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}', name) for name in artifacts):
            raise RequestError(502, 'ENGINE_RESPONSE_INVALID', 'The engine returned invalid artifact names.')
        for name in CONTEXT_ARTIFACTS & artifacts.keys():
            payload, _ = self.artifact(identifier, name)
            try:
                files[name] = payload.decode('utf-8')
            except UnicodeError:
                raise RequestError(502, 'ENGINE_RESPONSE_INVALID', 'The engine returned invalid source text.') from None
        # Do not follow artifact URLs supplied by a service response.
        return {**run, 'files': files, 'text': run['messages'][0].get('text', ''), 'answers': []}

    def edit_run(self, identifier, body):
        return self._request("POST", f"/api/v1/runs/{identifier}/edits", body)

    def answer_run(self, identifier, body, key=None):
        return self._request('POST', f'/api/v1/runs/{identifier}/answers', body, key)

    def artifact(self, identifier, name):
        return self._request('GET', f'/api/v1/runs/{identifier}/artifacts/{quote(name, safe="")}', raw=True)

    def deployment_status(self):
        value = self._request('GET', '/api/v1/deployments/config', limit=65536)
        if type(value.get('enabled')) is not bool or value.get('approval_required') is not True:
            raise RequestError(502, 'ENGINE_RESPONSE_INVALID', 'The engine returned invalid deployment settings.')
        return {'enabled': value['enabled'], 'approval_required': True}

    def create_deployment(self, identifier, body):
        return self._request('POST', f'/api/v1/runs/{identifier}/deployments', body, timeout=max(self.timeout, 30))

    def get_deployment(self, identifier):
        return self._request('GET', f'/api/v1/deployments/{identifier}', timeout=max(self.timeout, 30))

    def approve_deployment(self, identifier, body):
        return self._request('POST', f'/api/v1/deployments/{identifier}/apply', body, timeout=max(self.timeout, 30))

    def get_cost(self, identifier):
        return self._request('GET', f'/api/v1/runs/{identifier}/cost')

    @observe('tool.cost.estimate', 'tool')
    def calculate_cost(self, identifier, body, key=None):
        try:
            return self._request('POST', f'/api/v1/runs/{identifier}/cost', body, key, timeout=min(self.timeout, 10))
        except RequestError as error:
            if error.code == 'ENGINE_UNAVAILABLE':
                raise RequestError(503, 'COST_UNAVAILABLE', 'Price lookup is temporarily unavailable; the saved infrastructure is unchanged.') from None
            raise

    def create_project(self, name, files, key=None):
        return self._request('POST', '/api/v1/projects', {'name': name, 'files': files}, key)

    def get_project(self, identifier, revision=None):
        path = f'/api/v1/projects/{identifier}'
        return self._request('GET', path if revision is None else path + f'/revisions/{revision}')

    def project_history(self, identifier):
        return self._request('GET', f'/api/v1/projects/{identifier}/revisions')

    def revise_project(self, identifier, body, key=None):
        return self._request('POST', f'/api/v1/projects/{identifier}/revisions', body, key)

    def import_project_zip(self, name, payload, key=None):
        return self._request('POST', '/api/v1/projects/import-zip?name=' + quote(name, safe=''), payload, key)

    def project_artifact(self, identifier, revision, name):
        return self._request('GET', f'/api/v1/projects/{identifier}/revisions/{revision}/artifacts/{quote(name, safe="")}', raw=True)

    def close(self):
        pass
