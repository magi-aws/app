"""Keep generated code in Amazon S3. The local Git folder is only a cache that can be rebuilt.

Each conversation has one Git bundle (the full history) and readable copies of every version:
  chats/<conversation>/history.bundle
  chats/<conversation>/versions/<commit>/main.tf
"""

import os
from pathlib import Path
import shutil
import tempfile

from ..contracts import RequestError
from .git_store import LocalGitVersionStore

MARKER = "s3-revision"


def unavailable(message="Code storage on S3 is unavailable."):
    return RequestError(503, "VERSION_STORAGE_UNAVAILABLE", message)


class S3VersionStore(LocalGitVersionStore):
    name = "s3"

    def __init__(self, directory: Path, bucket: str, client=None):
        super().__init__(directory)
        self.bucket = bucket
        if client is None:
            import boto3
            from botocore.config import Config
            # Without an endpoint this is Amazon S3 with the role of the server.
            endpoint = os.getenv("IAC_VERSION_S3_ENDPOINT") or None
            # Demo keys have their own names so they never reach other AWS clients.
            demo = dict(aws_access_key_id=os.environ["IAC_VERSION_S3_KEY"], region_name="us-east-1",
                        aws_secret_access_key=os.environ["IAC_VERSION_S3_SECRET"]) if endpoint else {}
            client = boto3.client("s3", endpoint_url=endpoint, **demo, config=Config(
                connect_timeout=3, read_timeout=10, retries={"max_attempts": 3, "mode": "standard"},
                s3={"addressing_style": "path" if endpoint else "auto"}))
        self.client = client

    def _call(self, operation, **values):
        """Return None when the object does not exist."""
        from botocore.exceptions import BotoCoreError, ClientError
        try:
            return getattr(self.client, operation)(Bucket=self.bucket, **values)
        except ClientError as error:
            code = error.response.get("Error", {}).get("Code")
            if code in ("404", "NoSuchKey", "NotFound"):
                return None
            if code in ("PreconditionFailed", "ConditionalRequestConflict"):
                raise unavailable("Another server changed this code history. Try again.") from None
            raise unavailable() from None
        except BotoCoreError:
            raise unavailable() from None

    def _bundle(self, identifier):
        self._path(identifier)  # Validates the identifier before it becomes a key.
        return f"chats/{identifier}/history.bundle"

    def _head(self, path):
        if not (path / ".git").is_dir():
            return ""
        return self._git(path, "rev-parse", "--verify", "HEAD", allow_empty=True).stdout.decode().strip()

    def _marker(self, path):
        try:
            return (path / ".git" / MARKER).read_text().split()
        except OSError:
            return []

    def _sync(self, identifier):
        """Make the cache equal to S3. An unfinished upload is discarded and written again by save."""
        path, key = self._path(identifier), self._bundle(identifier)
        marker = self._marker(path)
        remote = self._call("head_object", Key=key)
        if remote is None:
            if marker:  # Deleted by another server.
                super().delete(identifier)
            return
        if marker == [remote["ETag"], self._head(path)]:
            return
        value = self._call("get_object", Key=key)
        if value is None:
            return
        try:
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix=".restore-", dir=self.directory) as temporary:
                bundle, copy = Path(temporary) / "history.bundle", Path(temporary) / "copy"
                with bundle.open("wb") as file:
                    shutil.copyfileobj(value["Body"], file)
                copy.mkdir(mode=0o700)
                self._git(copy, "init", "--quiet", "--initial-branch=main", "--object-format=sha1", "--template=")
                self._git(copy, "hash-object", "-w", "-t", "tree", "--stdin", payload=b"")
                self._git(copy, "fetch", "--quiet", "--update-head-ok", str(bundle), "main:main")
                self._git(copy, "reset", "--quiet", "--hard", "main")
                (copy / ".git" / MARKER).write_text(f'{value["ETag"]} {self._head(copy)}')
                super().delete(identifier)
                copy.rename(path)
        except OSError:
            raise unavailable("Could not restore code history from S3.") from None

    def _upload(self, identifier):
        path, key = self._path(identifier), self._bundle(identifier)
        marker, head = self._marker(path), self._head(path)
        if marker and marker[1] == head:
            return
        # Never replace a history that this server has not read.
        condition = {"IfMatch": marker[0]} if marker else {"IfNoneMatch": "*"}
        for name, text in super().read(identifier, head)["files"].items():
            self._call("put_object", Key=f"chats/{identifier}/versions/{head}/{name}", Body=text.encode(),
                       ContentType="text/plain; charset=utf-8")
        body = self._git(path, "bundle", "create", "--quiet", "-", "main").stdout
        saved = self._call("put_object", Key=key, Body=body, **condition)
        if saved is None:
            raise unavailable()
        try:
            (path / ".git" / MARKER).write_text(f'{saved["ETag"]} {head}')
        except OSError:
            raise unavailable() from None

    def _cached(self, identifier, commit):
        return super().has_commit(identifier, commit)

    def has_commit(self, identifier, commit):
        with self.locks[identifier]:
            if not self._cached(identifier, commit):
                self._sync(identifier)
            return self._cached(identifier, commit)

    def history(self, identifier):
        with self.locks[identifier]:
            self._sync(identifier)
            return super().history(identifier)

    def save(self, identifier, run_id, files):
        with self.locks[identifier]:
            self._sync(identifier)
            # The parent reads history through self; keep that read on the local commit.
            result = _Local(self).save(identifier, run_id, files)
            self._upload(identifier)
            return result

    def read(self, identifier, commit):
        self.has_commit(identifier, commit)
        return super().read(identifier, commit)

    def diff(self, identifier, base, target, cloud=False):
        for commit in filter(None, (base, target)):
            self.has_commit(identifier, commit)
        return super().diff(identifier, base, target, cloud)

    def delete(self, identifier):
        self._path(identifier)
        with self.locks[identifier]:
            while found := self._call("list_objects_v2", Prefix=f"chats/{identifier}/"):
                keys = [{"Key": item["Key"]} for item in found.get("Contents", [])]
                if not keys:
                    break
                if self._call("delete_objects", Delete={"Objects": keys, "Quiet": True}).get("Errors"):
                    raise unavailable("Could not delete code history.")
            super().delete(identifier)

    def upload_existing(self):
        """Copy histories made before S3 was enabled. Safe to run again."""
        moved = 0
        for path in sorted(self.directory.iterdir()) if self.directory.is_dir() else []:
            if path.name.startswith(".") or not self._head(path):
                continue
            with self.locks[path.name]:
                self._sync(path.name)
                if not self._marker(path):
                    self._upload(path.name)
                    moved += 1
        return moved


class _Local(LocalGitVersionStore):
    def __init__(self, store):
        self.directory, self.locks = store.directory, store.locks


def configured(directory: Path):
    bucket = os.getenv("IAC_VERSION_S3_BUCKET")
    return S3VersionStore(directory, bucket) if bucket else LocalGitVersionStore(directory)


if __name__ == "__main__":
    import sys
    store = configured(Path(sys.argv[1]))
    if not isinstance(store, S3VersionStore):
        sys.exit("Set IAC_VERSION_S3_BUCKET first.")
    print(f"Uploaded {store.upload_existing()} code histories to {store.bucket}.")
