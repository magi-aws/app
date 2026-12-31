"""Authenticated generated-code history and diff endpoints."""

from typing import Annotated
from fastapi import FastAPI, Path as RoutePath, Query, Request
from fastapi.concurrency import run_in_threadpool
from ..http import RunID, read_submission
from .service import CodeVersions


CommitID = Annotated[str, RoutePath(pattern="^[0-9a-f]{40}$")]


def add_version_routes(app: FastAPI, service: CodeVersions):
    @app.delete("/api/v1/conversations/{conversation_id}", tags=["Assistant"])
    def delete_conversation(conversation_id: RunID):
        return service.delete(conversation_id)

    @app.get("/api/v1/conversations/{conversation_id}/versions", tags=["Code versions"])
    def history(conversation_id: RunID):
        return service.history(conversation_id)

    @app.post(
        "/api/v1/conversations/{conversation_id}/versions", tags=["Code versions"]
    )
    async def save(conversation_id: RunID, request: Request):
        body, _key = await read_submission(request)
        return await run_in_threadpool(service.save, conversation_id, body)

    @app.get(
        "/api/v1/conversations/{conversation_id}/versions/diff", tags=["Code versions"]
    )
    def diff(
        conversation_id: RunID,
        target: Annotated[str, Query(pattern="^[0-9a-f]{40}$")],
        base: Annotated[str | None, Query(pattern="^[0-9a-f]{40}$")] = None,
        cloud: bool = False,
    ):
        service.check_history(conversation_id)
        return {
            "base": base,
            "target": target,
            "diff": service.store.diff(conversation_id, base, target, cloud),
        }

    @app.get(
        "/api/v1/conversations/{conversation_id}/versions/{commit}",
        tags=["Code versions"],
    )
    def read(conversation_id: RunID, commit: CommitID):
        service.check_history(conversation_id)
        return service.store.read(conversation_id, commit)
