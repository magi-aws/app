"""Generated-code versioning. Local Git is a replaceable storage adapter, never the app checkout."""

from collections import defaultdict
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
from typing import Protocol


from ..contracts import RequestError

FILES = {"main.tf", "main.tf.json", "README.md", "template.yaml"}
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


class VersionStore(Protocol):
    name: str
    def lock(self, identifier: str): ...
    def has_commit(self, identifier: str, commit: str) -> bool: ...
    def delete(self, identifier: str) -> None: ...
    def history(self, conversation_id: str) -> list[dict]: ...
    def save(
        self, conversation_id: str, run_id: str, files: dict[str, bytes]
    ) -> dict: ...
    def read(self, conversation_id: str, commit: str) -> dict: ...
    def diff(self, conversation_id: str, base: str | None, target: str, cloud: bool = False) -> str: ...


class LocalGitVersionStore:
    name = "local-git"

    def __init__(self, directory: Path):
        self.directory = directory
        self.locks = defaultdict(threading.RLock)

    def _path(self, identifier):
        if not re.fullmatch("[a-f0-9]{32}", identifier):
            raise RequestError(
                400, "INVALID_VERSION_INPUT", "Invalid conversation identifier."
            )
        return self.directory / identifier

    def _git(self, repository, *args, payload=None, allow_empty=False):
        env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith("GIT_")
        }
        env.update(
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_AUTHOR_NAME="MAGI AWS",
            GIT_AUTHOR_EMAIL="versions@magi.local",
            GIT_COMMITTER_NAME="MAGI AWS",
            GIT_COMMITTER_EMAIL="versions@magi.local",
        )
        try:
            result = subprocess.run(
                [
                    "git",
                    "-c",
                    f"core.hooksPath={os.devnull}",
                    "-c",
                    "commit.gpgsign=false",
                    "-c",
                    "core.autocrlf=false",
                    "-c",
                    "core.quotePath=false",
                    "-C",
                    str(repository),
                    *args,
                ],
                input=payload,
                capture_output=True,
                timeout=10,
                env=env,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise RequestError(
                503,
                "VERSION_STORAGE_UNAVAILABLE",
                "Code version storage is unavailable.",
            ) from None
        if result.returncode and not allow_empty:
            raise RequestError(
                503,
                "VERSION_STORAGE_UNAVAILABLE",
                "Code version storage could not complete this operation.",
            )
        return result

    def lock(self, identifier):
        return self.locks[identifier]

    def delete(self, identifier):
        path = self._path(identifier)
        try:
            if path.exists():
                shutil.rmtree(path)
        except OSError:
            raise RequestError(503, "VERSION_STORAGE_UNAVAILABLE", "Could not delete code history.") from None

    def has_commit(self, identifier, commit):
        path = self._path(identifier)
        return (path / ".git").is_dir() and self._git(
            path, "merge-base", "--is-ancestor", commit, "HEAD", allow_empty=True
        ).returncode == 0

    def history(self, conversation_id):
        repository = self._path(conversation_id)
        if not (repository / ".git").is_dir():
            return []
        with self.locks[conversation_id]:
            result = self._git(
                repository,
                "log",
                "-100",
                "--format=%H%x09%aI%x09%s%x09%(trailers:key=Run-ID,valueonly)",
                allow_empty=True,
            )
            if result.returncode:
                # An initialized repository can have no commits after a failed first save.
                if self._git(
                    repository, "rev-parse", "--verify", "HEAD", allow_empty=True
                ).returncode:
                    return []
                raise RequestError(
                    503,
                    "VERSION_STORAGE_UNAVAILABLE",
                    "Code version storage could not be read.",
                )
            return [
                {
                    "commit": parts[0],
                    "created_at": parts[1],
                    "message": parts[2],
                    "run_id": parts[3].strip(),
                }
                for line in result.stdout.decode().splitlines()
                if len(parts := line.split("\t", 3)) == 4
            ]

    def save(self, conversation_id, run_id, files):
        repository = self._path(conversation_id)
        if (
            not files
            or not any(name in files for name in ("main.tf", "main.tf.json"))
            or set(files) - FILES
        ):
            raise RequestError(
                400,
                "INVALID_VERSION_INPUT",
                "A version must contain generated Terraform files.",
            )
        if sum(len(value) for value in files.values()) > 4 * 1024 * 1024:
            raise RequestError(
                413,
                "VERSION_TOO_LARGE",
                "Generated files exceed the version size limit.",
            )
        with self.locks[conversation_id]:
            try:
                repository.mkdir(mode=0o700, parents=True, exist_ok=True)
                if not (repository / ".git").is_dir():
                    self._git(
                        repository,
                        "init",
                        "--quiet",
                        "--initial-branch=main",
                        "--object-format=sha1",
                        "--template=",
                    )
                    self._git(
                        repository,
                        "hash-object",
                        "-w",
                        "-t",
                        "tree",
                        "--stdin",
                        payload=b"",
                    )
                for name in FILES:
                    target = repository / name
                    if name in files:
                        # Store engine bytes unchanged. UI language never rewrites code.
                        target.write_bytes(files[name])
                        target.chmod(0o600)
                    else:
                        target.unlink(missing_ok=True)
                tracked = (
                    set(self._git(repository, "ls-files").stdout.decode().splitlines())
                    & FILES
                )
                self._git(
                    repository, "add", "--all", "--", *sorted(set(files) | tracked)
                )
                unchanged = (
                    self._git(
                        repository, "diff", "--cached", "--quiet", allow_empty=True
                    ).returncode
                    == 0
                )
                if not unchanged:
                    self._git(
                        repository,
                        "commit",
                        "--quiet",
                        "-m",
                        f"Generated Terraform\n\nRun-ID: {run_id}",
                    )
                current = self.history(conversation_id)[0]
                return {"version": current, "created": not unchanged}
            except OSError:
                raise RequestError(
                    503,
                    "VERSION_STORAGE_UNAVAILABLE",
                    "Code version storage is unavailable.",
                ) from None

    def _verify(self, repository, commit):
        if (
            not re.fullmatch("[0-9a-f]{40}", commit)
            or not (repository / ".git").is_dir()
        ):
            raise RequestError(
                404, "CODE_VERSION_NOT_FOUND", "Code version is unavailable."
            )
        if self._git(
            repository,
            "rev-parse",
            "--verify",
            f"{commit}^{{commit}}",
            allow_empty=True,
        ).returncode:
            raise RequestError(
                404, "CODE_VERSION_NOT_FOUND", "Code version is unavailable."
            )

    def read(self, conversation_id, commit):
        repository = self._path(conversation_id)
        with self.locks[conversation_id]:
            self._verify(repository, commit)
            names = (
                self._git(repository, "ls-tree", "--name-only", commit)
                .stdout.decode()
                .splitlines()
            )
            files = {
                name: self._git(repository, "show", f"{commit}:{name}").stdout.decode(
                    "utf-8"
                )
                for name in names
                if name in FILES
            }
            return {"commit": commit, "files": files}

    def diff(self, conversation_id, base, target, cloud=False):
        repository = self._path(conversation_id)
        with self.locks[conversation_id]:
            self._verify(repository, target)
            if base:
                self._verify(repository, base)
            return self._git(
                repository,
                "diff",
                "--no-ext-diff",
                "--no-textconv",
                "--unified=3",
                base or EMPTY_TREE,
                target,
                "--",
                *sorted({"template.yaml"} if cloud else FILES - {"template.yaml"}),
            ).stdout.decode("utf-8")
