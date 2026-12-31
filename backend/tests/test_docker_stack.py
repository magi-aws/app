"""Live app credentials are explicit, app-only runtime input and never build input."""

import base64
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/docker-stack.py'
spec = importlib.util.spec_from_file_location('docker_stack', SCRIPT)
stack = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stack)


class DockerModelConfigurationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        app = Path(directory.name)
        compose = app / 'infra/docker/compose.yaml'
        compose.parent.mkdir(parents=True)
        compose.write_text('services:\n  app:\n    environment:\n      IAC_LLM_PROVIDER: fixture\n')
        patcher = patch.object(stack, 'APP', app)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_configuration_accepts_only_model_settings_and_preserves_literal_dollars(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / '.env.docker.json'
            path.write_text(json.dumps({'IAC_LLM_PROVIDER': 'deepseek', 'DEEPSEEK_API_KEY': 'test$literal'}))
            value = stack.app_model_settings(path)
            self.assertEqual('test$$literal', value['DEEPSEEK_API_KEY'])
            path.write_text(json.dumps({'IAC_LLM_PROVIDER': 'deepseek', 'IAC_AUTH_PROVIDER': 'disabled'}))
            with self.assertRaises(ValueError):
                stack.app_model_settings(path)

    def test_runtime_override_targets_only_the_app_and_streams_secrets_over_stdin(self):
        settings = {'IAC_LLM_PROVIDER': 'deepseek', 'DEEPSEEK_API_KEY': 'test-secret-value'}
        with patch.object(stack.subprocess, 'run') as run:
            stack.runtime_compose(['wsl.exe', '-d', 'Ubuntu', '--exec', 'docker'], ['up', '-d'], settings)
        args, kwargs = run.call_args
        self.assertNotIn('test-secret-value', str(args))
        payload = json.loads(base64.b64decode(kwargs['input']))
        self.assertEqual({'app'}, set(payload['override']['services']))
        self.assertEqual(settings, payload['override']['services']['app']['environment'])
        self.assertIn('IAC_LLM_PROVIDER: fixture', payload['compose'])

    def test_private_runtime_files_are_excluded_from_build_archive(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            backend = root / 'app/backend'
            backend.mkdir(parents=True)
            (backend / 'source.py').write_text('pass')
            (backend / '.env.docker.json').write_text('private-test-value')
            with patch.object(stack, 'ROOT', root):
                data = stack.context()
            self.assertNotIn(b'private-test-value', data)
            with tarfile.open(fileobj=io.BytesIO(data)) as archive:
                self.assertIn('app/backend/source.py', archive.getnames())
                self.assertFalse(any('.env' in name for name in archive.getnames()))

    def test_automated_tests_explicitly_start_the_fixture_stack(self):
        with patch('sys.argv', ['docker-stack.py', 'test']), patch.object(stack, 'docker_command', return_value=['docker']), patch.object(stack.subprocess, 'run') as run:
            stack.main()
        self.assertEqual(2, run.call_count)
        self.assertEqual(['up', '-d'], run.call_args_list[0].args[0][-2:])
        self.assertIn(b'IAC_LLM_PROVIDER: fixture', run.call_args_list[0].kwargs['input'])
        self.assertIn('tests', run.call_args_list[1].args[0])

    def test_up_reuses_the_explicitly_saved_app_configuration(self):
        private = stack.APP / 'backend/.env.docker.json'
        private.parent.mkdir()
        private.write_text(json.dumps({'IAC_LLM_PROVIDER': 'deepseek', 'DEEPSEEK_API_KEY': 'test-only'}))
        with patch('sys.argv', ['docker-stack.py', 'up']), patch.object(stack, 'docker_command', return_value=['docker']), patch.object(stack, 'runtime_compose') as apply:
            stack.main()
        self.assertEqual('deepseek', apply.call_args.args[2]['IAC_LLM_PROVIDER'])

    def test_database_credentials_stay_private_across_compose_runs(self):
        settings = stack.database_settings()
        self.assertEqual(3, len(set(settings.values())))
        self.assertTrue(settings == stack.database_settings())
        self.assertEqual(0o600, (stack.APP / 'backend/.env.postgres.json').stat().st_mode & 0o777)
        with patch.object(stack.subprocess, 'run') as run:
            stack.runtime_compose(['wsl.exe', '--exec', 'docker'], ['up', '-d'], {})
        args, kwargs = run.call_args
        self.assertFalse(any(value in str(args) for value in settings.values()))
        self.assertTrue(settings == json.loads(base64.b64decode(kwargs['input']))['database'])

    def test_observability_credentials_are_private_stable_and_excluded_from_build(self):
        path = stack.APP / 'backend/.env.observability.json'
        first = stack.observability_settings(path, create=True)
        self.assertEqual(first, stack.observability_settings(path, create=True))
        self.assertEqual(0o600, path.stat().st_mode & 0o777)
        self.assertTrue(first['LANGFUSE_SECRET_KEY'].startswith('sk-lf-'))
        self.assertNotEqual(first['LF_ADMIN_PASSWORD'], first['LF_DATABASE_PASSWORD'])
        path.write_text(json.dumps({**first, 'UNEXPECTED_SECRET': 'value'}))
        with self.assertRaises(ValueError): stack.observability_settings(path)

    def test_observability_secrets_are_streamed_and_never_command_arguments(self):
        (stack.APP/'infra/docker/observability.yaml').write_text('services: {}')
        settings = stack.observability_settings(stack.APP/'backend/.env.observability.json', create=True)
        with patch.object(stack.subprocess, 'run') as run:
            stack.runtime_compose(['docker'], ['up', '-d'], {}, settings)
        args, kwargs = run.call_args
        self.assertNotIn(settings['LF_ADMIN_PASSWORD'], str(args))
        payload = json.loads(base64.b64decode(kwargs['input']))
        self.assertEqual(settings, payload['environment'])
        self.assertEqual('services: {}', payload['observability'])
