"""Read-only operational overview from saved app decisions and reported engine capabilities."""

from datetime import datetime, timezone
import os
from urllib.parse import urlsplit

from fastapi import FastAPI

from .contracts import RequestError


def dashboard_url(name):
    value = os.getenv(name, '').strip()
    try:
        url = urlsplit(value)
        if (url.scheme in {'http', 'https'} and url.hostname and not url.username
                and not url.password and not url.query and not url.fragment):
            return value
    except ValueError:
        pass
    return None


class OperationsService:
    def __init__(self, repository, engine, model):
        self.repository, self.engine, self.model = repository, engine, model
        self.dashboards = {
            'langfuse': dashboard_url('IAC_LANGFUSE_DASHBOARD_URL'),
            'metrics': dashboard_url('IAC_METRICS_DASHBOARD_URL'),
            'logs': dashboard_url('IAC_LOGS_DASHBOARD_URL'),
        }

    def get(self):
        result = self.repository.activity_overview()
        report, error = None, None
        try:
            report = self.engine.observability()
        except RequestError as problem:
            error = {'code': problem.code}
        return {**result, 'observed_at': datetime.now(timezone.utc).isoformat(),
                'app': {'provider': self.model.name if self.model else 'fixture', 'storage': 'sqlite'},
                'engine': {'mode': self.engine.mode, 'report': report, 'error': error},
                'dashboards': self.dashboards}


def add_operations_routes(app: FastAPI, service: OperationsService):
    @app.get('/api/v1/operations', tags=['Observability'])
    def operations():
        return service.get()
