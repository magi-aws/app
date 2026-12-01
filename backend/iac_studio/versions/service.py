"""Generated-source capture use cases; persistence is injected through VersionStore."""

from ..contracts import RequestError
from .git_store import FILES, VersionStore


class CodeVersions:
    def __init__(self, assistant, engine, store: VersionStore):
        self.assistant, self.engine, self.store = assistant, engine, store
        self.saved_runs = set()

    def capture_ready(self, identifier, run):
        signature = (identifier, run["run_id"], run.get("run_version"))
        if signature in self.saved_runs:
            return
        files = {
            name: value.encode("utf-8") if isinstance(value, str) else value
            for name, value in run.get("files", {}).items()
            if name in FILES
        }
        if not any(name in files for name in ("main.tf", "main.tf.json")):
            for name in FILES & run.get("artifacts", {}).keys():
                files[name] = self.engine.artifact(run["run_id"], name)[0]
        for value in files.values():
            try:
                value.decode("utf-8")
            except UnicodeError:
                raise RequestError(
                    502,
                    "ENGINE_RESPONSE_INVALID",
                    "Generated source is not valid UTF-8.",
                ) from None
        self.store.save(identifier, run["run_id"], files)
        self.saved_runs.add(signature)

    def history(self, identifier):
        self.assistant.repository.get(identifier)
        return {
            "branch": "main",
            "storage": "local-git",
            "versions": self.store.history(identifier),
        }

    def save(self, identifier, body):
        if not isinstance(body, dict) or set(body) != {"expected_run_id"}:
            raise RequestError(
                400, "INVALID_VERSION_INPUT", "Specify the generated run to save."
            )
        current = self.assistant.get(identifier)
        run = current.get("run")
        if not run or run["status"] != "SUCCEEDED":
            raise RequestError(
                409,
                "CODE_NOT_READY",
                "Complete a generation run before saving a code version.",
            )
        if body["expected_run_id"] != run["run_id"]:
            raise RequestError(
                409,
                "STALE_CONVERSATION",
                "The generated run changed. Refresh before saving a version.",
            )
        files = {}
        for name in FILES & run.get("artifacts", {}).keys():
            value, _ = self.engine.artifact(run["run_id"], name)
            try:
                value.decode("utf-8")
            except UnicodeError:
                raise RequestError(
                    502,
                    "ENGINE_RESPONSE_INVALID",
                    "Generated source is not valid UTF-8.",
                ) from None
            files[name] = value
        return self.store.save(identifier, run["run_id"], files)
