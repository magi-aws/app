"""Generated-source capture use cases; persistence is injected through VersionStore."""

import logging

from ..contracts import RequestError
from .git_store import FILES, VersionStore


class CodeVersions:
    def __init__(self, assistant, engine, store: VersionStore):
        self.assistant, self.engine, self.store = assistant, engine, store
        self.saved_runs = set()

    def check_history(self, identifier):
        state = self.assistant.repository.get(identifier)
        head = state.get("code_head")
        legacy = "code_head" not in state and (state.get("last_run") or {}).get("status") == "SUCCEEDED"
        if (head and not self.store.has_commit(identifier, head)) or (legacy and not self.store.history(identifier)):
            logging.getLogger(__name__).error("Missing Git history for conversation %s", identifier)
            raise RequestError(503, "HISTORY_MISSING", "Code history is missing. Restore the matching backup.")
        return state

    def _save(self, identifier, run_id, files):
        with self.store.lock(identifier):
            self.check_history(identifier)
            result = self.store.save(identifier, run_id, files)
            self.assistant.repository.record_version(identifier, result["version"]["commit"])
            return result

    def capture_ready(self, identifier, run):
        signature = (identifier, run["run_id"], run.get("run_version"))
        self.check_history(identifier)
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
        self._save(identifier, run["run_id"], files)
        self.saved_runs.add(signature)

    def delete(self, identifier):
        repository = self.assistant.repository
        with self.store.lock(identifier):
            state = repository.get(identifier)
            if state.get("pending"):
                raise RequestError(409, "TURN_IN_PROGRESS", "Wait for the current turn to finish.")
            for run_id in set(state["runs"]) - repository.other_runs(identifier):
                self.engine.delete_run(run_id)
            self.store.delete(identifier)
            repository.delete(identifier)
            self.saved_runs = {item for item in self.saved_runs if item[0] != identifier}
        return {"deleted": True}

    def history(self, identifier):
        self.check_history(identifier)
        return {
            "branch": "main",
            "storage": self.store.name,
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
        return self._save(identifier, run["run_id"], files)
