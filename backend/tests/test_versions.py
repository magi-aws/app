import concurrent.futures
import os
from pathlib import Path
import tempfile
import time
import unittest
from test_engine_integration import confirmation
from unittest.mock import patch
from iac_studio.contracts import RequestError
from iac_studio.versions import LocalGitVersionStore
from iac_studio.web import create_web_app
from test_engine_integration import call, serve


class LocalGitTests(unittest.TestCase):
    def test_commits_diff_deduplication_and_conversation_isolation(self):
        with tempfile.TemporaryDirectory() as directory:
            store = LocalGitVersionStore(Path(directory) / 'versions')
            first = b'# English generated code\nresource "aws_s3_bucket" "app" {\n  bucket_prefix = "first"\n}\n'
            files = {'main.tf': first, 'README.md': b'# Generated Terraform\n'}
            saved = store.save('a' * 32, 'b' * 32, files)
            self.assertTrue(saved['created'])
            initial = saved['version']['commit']
            self.assertEqual('b' * 32, saved['version']['run_id'])
            self.assertFalse(store.save('a' * 32, 'b' * 32, files)['created'])
            latest = store.save('a' * 32, 'c' * 32, {'main.tf': first.replace(b'first', b'second')})['version']['commit']
            self.assertNotEqual(initial, latest)
            self.assertEqual(2, len(LocalGitVersionStore(Path(directory) / 'versions').history('a' * 32)))
            self.assertEqual(first.decode(), store.read('a' * 32, initial)['files']['main.tf'])
            self.assertNotIn('README.md', store.read('a' * 32, latest)['files'])
            diff = store.diff('a' * 32, initial, latest)
            self.assertIn('-  bucket_prefix = "first"', diff)
            self.assertIn('+  bucket_prefix = "second"', diff)
            self.assertIn('+resource "aws_s3_bucket"', store.diff('a' * 32, None, initial))
            self.assertEqual('', store.diff('a' * 32, latest, latest))
            for conversation, commit in [('d' * 32, initial), ('a' * 32, '--output=/tmp/bad'), ('../../', initial)]:
                with self.assertRaises(RequestError): store.read(conversation, commit)

    def test_concurrent_saves_create_one_version(self):
        with tempfile.TemporaryDirectory() as directory:
            store = LocalGitVersionStore(Path(directory))
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                values = list(pool.map(lambda _: store.save('a' * 32, 'b' * 32, {'main.tf': b'terraform {}\n'}), range(4)))
            self.assertEqual(1, sum(value['created'] for value in values))
            self.assertEqual(1, len(store.history('a' * 32)))

    def test_git_unavailable_returns_safe_error(self):
        with tempfile.TemporaryDirectory() as directory, patch('iac_studio.versions.git_store.subprocess.run', side_effect=FileNotFoundError('sensitive-host-details')):
            with self.assertRaises(RequestError) as error:
                LocalGitVersionStore(Path(directory)).save('a' * 32, 'b' * 32, {'main.tf': b'terraform {}'})
            self.assertEqual('VERSION_STORAGE_UNAVAILABLE', error.exception.code)
            self.assertNotIn('sensitive', str(error.exception))


class VersionHTTPTests(unittest.TestCase):
    def test_user_can_save_and_compare_generated_terraform(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            'IAC_ENGINE_MODE': 'embedded', 'IAC_LLM_PROVIDER': 'fixture', 'IAC_VALIDATION': 'catalog',
            'IAC_WORKFLOW': 'python', 'IAC_API_TOKEN': 'app-test-token', 'IAC_ADMIN_API_TOKEN': 'admin-only-token',
            'IAC_COST_PROVIDER': 'disabled', 'IAC_LANGFUSE': '0',
        }, clear=True):
            app = create_web_app(Path(directory) / 'app.sqlite', None)
            with serve(app) as base:
                def settled(value):
                    _, value = call(base, '/api/v1/conversations/' + value['conversation_id'] + '/messages', confirmation(value))
                    for _ in range(1500):
                        _, value = call(base, '/api/v1/conversations/' + value['conversation_id'])
                        if value['run'] and value['run']['status'] in {'SUCCEEDED', 'FAILED', 'WAITING_FOR_INPUT'}: return value
                        time.sleep(.01)
                    self.fail('Generation did not complete')
                _, value = call(base, '/api/v1/conversations', {'text': 'Tạo S3 private ở Tokyo.'})
                value = settled(value)
                self.assertEqual('SUCCEEDED', value['run']['status'])
                path = f"/api/v1/conversations/{value['conversation_id']}/versions"
                self.assertEqual(1, len(call(base, path)[1]['versions']))
                status, saved = call(base, path, {'expected_run_id': value['run']['run_id']})
                self.assertEqual(200, status, saved)
                self.assertFalse(saved['created'])
                initial = saved['version']['commit']
                self.assertEqual(200, call(base, path + '/' + initial)[0])
                self.assertEqual(401, call(base, path, token='wrong')[0])
                self.assertEqual(409, call(base, path, {'expected_run_id': 'f' * 32})[0])
                _, value = call(base, f"/api/v1/conversations/{value['conversation_id']}/messages", {
                    'text': 'Tạo S3 private có versioning ở Singapore.', 'context': [], 'expected_version': value['version'],
                })
                value = settled(value)
                self.assertEqual('SUCCEEDED', value['run']['status'])
                status, saved = call(base, path, {'expected_run_id': value['run']['run_id']})
                self.assertEqual(200, status, saved)
                target = saved['version']['commit']
                self.assertNotEqual(initial, target)
                self.assertEqual(2, len(call(base, path)[1]['versions']))
                status, diff = call(base, path + '/diff?base=' + initial + '&target=' + target)
                self.assertEqual(200, status)
                self.assertIn('ap-northeast-1', diff['diff'])
                self.assertIn('ap-southeast-1', diff['diff'])
                self.assertEqual(404, call(base, '/api/v1/operations')[0])
                self.assertEqual('user', call(base, '/api/v1/ready')[1]['role'])

    def test_failed_auto_capture_preserves_completed_outputs_and_can_recover(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            'IAC_ENGINE_MODE': 'embedded', 'IAC_LLM_PROVIDER': 'fixture', 'IAC_VALIDATION': 'catalog',
            'IAC_WORKFLOW': 'python', 'IAC_API_TOKEN': 'app-test-token', 'IAC_COST_PROVIDER': 'disabled',
        }, clear=True):
            app = create_web_app(Path(directory) / 'app.sqlite', None)
            with serve(app) as base:
                with patch.object(app.state.code_versions.store, 'save', side_effect=RequestError(503, 'VERSION_STORAGE_UNAVAILABLE', 'Code storage unavailable.')):
                    _, value = call(base, '/api/v1/conversations', {'text': 'Create a private S3 bucket with versioning in Tokyo.'})
                    path = '/api/v1/conversations/' + value['conversation_id']
                    _, value = call(base, path + '/messages', confirmation(value))
                    for _ in range(1500):
                        _, value = call(base, path)
                        if value['run'] and value['run']['status'] == 'SUCCEEDED': break
                        time.sleep(.01)
                    self.assertEqual('SUCCEEDED', value['run']['status'])
                    self.assertEqual('VERSION_STORAGE_UNAVAILABLE', value['code_version_error']['code'])
                    self.assertEqual([], call(base, path + '/versions')[1]['versions'])
                    self.assertEqual(200, call(base, value['run']['artifacts']['main.tf'], raw=True)[0])
                status, saved = call(base, path + '/versions', {'expected_run_id': value['run']['run_id']})
                self.assertEqual(200, status)
                self.assertRegex(saved['version']['commit'], '^[0-9a-f]{40}$')
                self.assertEqual(1, len(call(base, path + '/versions')[1]['versions']))
