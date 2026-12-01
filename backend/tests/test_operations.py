"""Operational UI data stays read-only, authenticated and free of conversation contents."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from iac_studio.engine.remote import HttpEngine
from iac_studio.web import create_web_app
from test_engine_integration import call, serve


class OperationsTests(unittest.TestCase):
    def test_saved_activity_counts_and_metadata_exclude_source_and_provider_keys(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            'IAC_ENGINE_MODE': 'disabled', 'IAC_LLM_PROVIDER': 'fixture', 'IAC_API_TOKEN': 'app-test-token',
            'IAC_LANGFUSE_DASHBOARD_URL': 'https://example.com/?token=never-expose-this',
            'IAC_METRICS_DASHBOARD_URL': 'https://example.com/metrics',
            'IAC_LOGS_DASHBOARD_URL': 'https://user:password@example.com/',
        }, clear=True):
            app = create_web_app(Path(directory) / 'app.sqlite', None)
            with serve(app) as base:
                self.assertEqual(401, call(base, '/api/v1/operations', token='wrong')[0])
                status, value = call(base, '/api/v1/operations')
                self.assertEqual(200, status)
                self.assertEqual(0, value['summary']['decisions'])
                self.assertIsNone(value['summary']['average_route_ms'])
                secret_text = 'S3 là gì? private-content-not-for-observability'
                call(base, '/api/v1/conversations', {'text': secret_text})
                _, value = call(base, '/api/v1/operations')
                self.assertEqual(1, value['summary']['conversations'])
                self.assertEqual(1, value['summary']['decisions'])
                self.assertEqual(0, value['summary']['errors'])
                self.assertEqual('advise', value['events'][0]['action'])
                self.assertIsNone(value['dashboards']['langfuse'])
                self.assertIsNone(value['dashboards']['logs'])
                self.assertEqual('https://example.com/metrics', value['dashboards']['metrics'])
                self.assertNotIn(secret_text, json.dumps(value))
                self.assertNotIn('never-expose-this', json.dumps(value))
                self.assertEqual('ENGINE_NOT_CONFIGURED', value['engine']['error']['code'])

    def test_remote_engine_reports_configuration_without_claiming_delivery(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            'IAC_LLM_PROVIDER': 'fixture', 'IAC_API_TOKEN': 'app-test-token',
        }, clear=True):
            from iac_agent.api import create_app
            from iac_agent.service import RunService, RunStore
            from iac_agent.workflow import Workflow
            engine = create_app(RunService(RunStore(Path(directory) / 'engine.sqlite'), Workflow()), token='engine-test-token')
            with serve(engine) as upstream:
                app = create_web_app(Path(directory) / 'app.sqlite', None, engine=HttpEngine(upstream, token='engine-test-token'))
                with serve(app) as base:
                    _, value = call(base, '/api/v1/operations')
                    self.assertEqual('http', value['engine']['mode'])
                    self.assertIsNone(value['engine']['error'])
                    self.assertEqual('fixture', value['engine']['report']['provider'])
                    self.assertEqual({'configured': False, 'coverage': 'run-summary', 'delivery_verified': False},
                                     value['engine']['report']['langfuse'])
                    self.assertNotIn('engine-test-token', json.dumps(value))
