"""Runs only against a throwaway S3 server: IAC_TEST_S3_ENDPOINT, IAC_TEST_S3_BUCKET, IAC_VERSION_S3_KEY and IAC_VERSION_S3_SECRET."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid

from iac_studio.contracts import RequestError
from iac_studio.versions import LocalGitVersionStore, S3VersionStore, version_store


def code(name, extra=None):
    return {'main.tf': f'resource "aws_s3_bucket" "app" {{ bucket = "{name}" }}\n'.encode(), **(extra or {})}


class StoreChoice(unittest.TestCase):
    def test_local_git_stays_the_default(self):
        with patch.dict(os.environ):
            os.environ.pop('IAC_VERSION_S3_BUCKET', None)
            self.assertIs(LocalGitVersionStore, type(version_store(Path('unused'))))


@unittest.skipUnless(os.getenv('IAC_TEST_S3_ENDPOINT'), 'needs a test S3 server')
class S3VersionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.bucket = os.environ['IAC_TEST_S3_BUCKET']
        environment = patch.dict(os.environ, IAC_VERSION_S3_ENDPOINT=os.environ['IAC_TEST_S3_ENDPOINT'])
        environment.start()
        self.addCleanup(environment.stop)
        self.chat = uuid.uuid4().hex
        self.store = self.server('one')
        self.addCleanup(lambda: self.server('cleanup').delete(self.chat))

    def server(self, name):
        return S3VersionStore(self.root / name, self.bucket)

    def keys(self):
        found = self.store.client.list_objects_v2(Bucket=self.bucket, Prefix=f'chats/{self.chat}/')
        return [item['Key'].split('/', 2)[2] for item in found.get('Contents', [])]

    def test_a_new_server_restores_history_code_and_diff(self):
        first = self.store.save(self.chat, 'b' * 32, code('first', {'README.md': b'# one\n'}))['version']['commit']
        second = self.store.save(self.chat, 'c' * 32, code('second'))['version']['commit']
        self.assertFalse(self.store.save(self.chat, 'c' * 32, code('second'))['created'])
        self.assertEqual({'history.bundle', f'versions/{first}/main.tf', f'versions/{first}/README.md',
                          f'versions/{second}/main.tf'}, set(self.keys()))
        other = self.server('two')
        self.assertTrue(other.has_commit(self.chat, first))
        self.assertEqual(self.store.history(self.chat), other.history(self.chat))
        self.assertEqual(code('first')['main.tf'].decode(), other.read(self.chat, first)['files']['main.tf'])
        self.assertIn('+resource "aws_s3_bucket" "app" { bucket = "second" }', other.diff(self.chat, first, second))
        self.assertIn('+# one', self.server('three').diff(self.chat, None, first))

    def test_two_servers_continue_one_history(self):
        other = self.server('two')
        self.store.save(self.chat, 'b' * 32, code('first'))
        other.save(self.chat, 'c' * 32, code('second'))
        third = self.store.save(self.chat, 'd' * 32, code('third'))['version']['commit']
        self.assertEqual(['d' * 32, 'c' * 32, 'b' * 32], [item['run_id'] for item in other.history(self.chat)])
        self.assertTrue(other.has_commit(self.chat, third))

    def test_a_race_does_not_replace_the_other_history(self):
        other = self.server('two')
        self.store.save(self.chat, 'b' * 32, code('first'))
        other.history(self.chat)
        upload = self.store._upload

        def late(identifier):
            other.save(self.chat, 'c' * 32, code('second'))
            upload(identifier)
        with patch.object(self.store, '_upload', late), self.assertRaises(RequestError) as raised:
            self.store.save(self.chat, 'd' * 32, code('third'))
        self.assertEqual(503, raised.exception.status)
        self.assertEqual(['c' * 32, 'b' * 32], [item['run_id'] for item in self.store.history(self.chat)])

    def test_failed_upload_can_be_repeated(self):
        self.store.save(self.chat, 'b' * 32, code('first'))
        with patch.object(self.store, '_upload', side_effect=RequestError(503, 'X', 'x')), self.assertRaises(RequestError):
            self.store.save(self.chat, 'c' * 32, code('second'))
        self.assertTrue(self.store.save(self.chat, 'c' * 32, code('second'))['created'])
        self.assertEqual(2, len(self.server('two').history(self.chat)))

    def test_delete_removes_objects_and_every_cache(self):
        self.store.save(self.chat, 'b' * 32, code('first'))
        other = self.server('two')
        self.assertEqual(1, len(other.history(self.chat)))
        self.store.delete(self.chat)
        self.assertEqual([], self.keys())
        self.assertEqual([], other.history(self.chat))

    def test_existing_histories_are_uploaded_once(self):
        old = LocalGitVersionStore(self.root / 'one').save(self.chat, 'b' * 32, code('first'))['version']['commit']
        self.assertEqual(1, self.store.upload_existing())
        self.assertEqual(0, self.store.upload_existing())
        self.assertEqual(old, self.server('two').history(self.chat)[0]['commit'])

    def test_unavailable_storage_is_reported(self):
        store = S3VersionStore(self.root / 'x', 'missing-' + self.chat)
        with self.assertRaises(RequestError) as raised:
            store.save(self.chat, 'b' * 32, code('first'))
        self.assertEqual('VERSION_STORAGE_UNAVAILABLE', raised.exception.code)
        with self.assertRaises(RequestError):
            self.store.save('../bad', 'b' * 32, code('first'))


if __name__ == '__main__':
    unittest.main()
