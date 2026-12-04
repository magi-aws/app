"""Read-only activity and live dependency checks; upstream bodies and secrets stay private."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.client import HTTPException
import os
import sqlite3
from time import perf_counter
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request as URLRequest, build_opener

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .contracts import RequestError
from .engine.remote import NoRedirect
from .tracing import provider as trace_provider


def safe_url(value):
    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        return None
    try:
        url = urlsplit(value)
        if (url.scheme in {'http', 'https'} and url.hostname and not url.username
                and not url.password and not url.query and not url.fragment):
            url.port  # Reject malformed ports before making any request.
            return value
    except ValueError:
        pass
    return None


def dashboard_url(name):
    return safe_url(os.getenv(name, '').strip())


def observation(identifier, name, status, detail, started=None, code=None):
    return {'id': identifier, 'name': name, 'status': status, 'detail': detail,
            'checked_at': datetime.now(timezone.utc).isoformat(),
            'latency_ms': round((perf_counter() - started) * 1000, 2) if started is not None else None,
            **({'error_code': code} if code else {})}


class OperationsService:
    def __init__(self, repository, engine, model):
        self.repository, self.engine, self.model = repository, engine, model
        self.maintenance = os.getenv('IAC_MAINTENANCE_MODE', '0') == '1'
        self.dashboards = {name: dashboard_url(f'IAC_{name.upper()}_DASHBOARD_URL')
                           for name in ('langfuse', 'metrics', 'logs')}
        # Probe explicit administrator-provided health endpoints, never dashboard links.
        self.probes = {name: (os.getenv(f'IAC_{name.upper()}_HEALTH_URL', '').strip(),
                             os.getenv(f'IAC_{name.upper()}_HEALTH_TOKEN', '').strip())
                       for name in self.dashboards}
        self.trace_provider = trace_provider()
        if self.trace_provider == 'langsmith':
            self.dashboards['tracing'] = dashboard_url('IAC_LANGSMITH_DASHBOARD_URL')
            self.probes['langfuse'] = (os.getenv('IAC_LANGSMITH_HEALTH_URL', '').strip(), '')

    def _engine(self):
        started = perf_counter()
        try:
            report = self.engine.observability()
            check = observation('engine', 'Multi-agent engine', 'up',
                                'Engine API status request succeeded.' if self.engine.mode == 'http'
                                else 'Embedded engine is responding.', started)
            return check, report, None
        except RequestError as problem:
            disabled = self.engine.mode == 'disabled'
            missing = problem.code == 'ROUTE_NOT_FOUND'
            status = 'not_configured' if disabled else 'unverified' if missing else 'down'
            detail = ('No generation engine is configured.' if disabled else
                      'This engine does not support the status endpoint.' if missing else
                      'The engine could not return a valid authenticated status response.')
            return observation('engine', 'Multi-agent engine', status, detail, started, problem.code), None, {'code': problem.code}
        except Exception:
            # A failed adapter must not hide the remaining dependency checks.
            return observation('engine', 'Multi-agent engine', 'down', 'Engine status check failed.',
                               started, 'ENGINE_CHECK_FAILED'), None, {'code': 'ENGINE_CHECK_FAILED'}

    def _storage(self):
        started = perf_counter()
        try:
            self.repository.check_health()
            return observation('storage', self.repository.storage_label + ' storage', 'up', 'The conversation database is readable.', started)
        except (OSError, sqlite3.Error):
            return observation('storage', self.repository.storage_label + ' storage', 'down', 'The conversation database is unavailable.',
                               started, 'STORAGE_UNAVAILABLE')

    def _probe(self, name):
        title = {'langfuse': 'Langfuse', 'metrics': 'Metrics service', 'logs': 'Log service'}[name]
        if name == 'langfuse' and self.trace_provider == 'langsmith':
            title = 'LangSmith'
        value, token = self.probes[name]
        if not value:
            linked = bool(self.dashboards.get('tracing') if name == 'langfuse' and self.trace_provider == 'langsmith'
                          else self.dashboards[name])
            return observation(name, title, 'unverified' if linked else 'not_configured',
                               'Dashboard linked; no health endpoint configured.' if linked else 'No health endpoint configured.')
        url = safe_url(value)
        if not url or '\r' in token or '\n' in token:
            return observation(name, title, 'down', 'Health endpoint configuration is invalid.', code='HEALTH_CONFIG_INVALID')
        started = perf_counter()
        headers = {'Accept': 'application/json, text/plain'}
        if token:
            headers['Authorization'] = f'Bearer {token}'
        try:
            # Redirects are errors so a login page cannot masquerade as a healthy service,
            # and a service token cannot be forwarded to a different destination.
            with build_opener(NoRedirect()).open(URLRequest(url, headers=headers), timeout=3) as response:
                if not 200 <= response.status < 300:
                    raise ValueError
            return observation(name, title, 'up', 'Health endpoint returned a successful response.', started)
        except HTTPError as error:
            with error:
                code = 'HEALTH_AUTH_FAILED' if error.code in {401, 403} else 'HEALTH_HTTP_ERROR'
            return observation(name, title, 'down', 'Health endpoint rejected the check.', started, code)
        except (OSError, URLError, ValueError, HTTPException):
            return observation(name, title, 'down', 'Health endpoint is unreachable or timed out.', started, 'HEALTH_UNAVAILABLE')

    def _collect(self):
        with ThreadPoolExecutor(max_workers=5) as pool:
            engine_future = pool.submit(self._engine)
            storage_future = pool.submit(self._storage)
            services = [pool.submit(self._probe, name) for name in self.probes]
            engine, report, error = engine_future.result()
            storage = storage_future.result()
            checks = [observation('backend', 'Application backend', 'up', 'The backend is responding.'), storage, engine,
                      observation('model', 'Assistant model', 'unverified' if self.model else 'not_configured',
                                  'Provider configured; no billable model request is sent by health checks.' if self.model
                                  else 'Offline fixture mode; no external model configured.'),
                      *(future.result() for future in services)]
        if report:
            for check in checks:
                configured = ((report.get('tracing') or report['langfuse'])['configured']
                              if check['id'] == 'langfuse' else report['metrics']['configured'])
                if (check['id'] in {'langfuse', 'metrics'} and configured
                        and check['status'] == 'not_configured'):
                    check.update(status='unverified', detail='Engine exporter configured; service health and trace delivery are not verified.')
        degraded = any(check['status'] == 'down' or (check['id'] == 'engine' and check['status'] == 'unverified') for check in checks)
        health = {'status': 'degraded' if degraded else 'healthy',
                  'checked_at': datetime.now(timezone.utc).isoformat(), 'checks': checks}
        return health, report, error

    def status(self):
        return self._collect()[0]

    def readiness(self):
        if self.maintenance:
            return JSONResponse({'error': {'code': 'MAINTENANCE_MODE'}}, status_code=503, headers={'Retry-After': '30'})
        storage = self._storage()
        if storage['status'] != 'up':
            return JSONResponse({'error': {'code': 'BACKEND_NOT_READY'}}, status_code=503, headers={'Retry-After': '10'})
        return {'status': 'ready', 'engine_mode': self.engine.mode, 'checked_at': storage['checked_at']}

    def get(self):
        health, report, error = self._collect()
        result = {'summary': {'conversations': 0, 'decisions': 0, 'errors': 0, 'average_route_ms': None}, 'events': []}
        try:
            if next(check for check in health['checks'] if check['id'] == 'storage')['status'] == 'down':
                raise sqlite3.OperationalError
            result = self.repository.activity_overview()
        except (OSError, sqlite3.Error):
            result['activity_error'] = {'code': 'STORAGE_UNAVAILABLE'}
            health['status'] = 'degraded'
            for check in health['checks']:
                if check['id'] == 'storage':
                    check.update(status='down', detail='Saved activity could not be read.', error_code='STORAGE_UNAVAILABLE')
        return {**result, 'observed_at': health['checked_at'], 'health': health,
                'app': {'provider': self.model.name if self.model else 'fixture', 'storage': self.repository.storage_label,
                        'intake_runtime': 'langgraph'},
                'engine': {'mode': self.engine.mode, 'report': report, 'error': error},
                'dashboards': self.dashboards}


def add_operations_routes(app: FastAPI, service: OperationsService):
    @app.get('/api/v1/ready', tags=['Observability'])
    def ready(request: Request):
        result = service.readiness()
        if isinstance(result, dict):
            result['role'] = request.state.role
            result['capabilities'] = {'observability': request.state.role == 'admin'}
        return result

    @app.get('/api/v1/operations', tags=['Observability'])
    def operations():
        return service.get()

    @app.get('/api/v1/status', tags=['Observability'])
    def status():
        return service.status()
