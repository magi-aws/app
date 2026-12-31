"""Register workspace and operator endpoints on separate applications."""

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool

from ..http import read_submission
from .service import Support


def add_support_routes(app: FastAPI, service: Support):
    @app.get("/api/v1/feedback")
    def feedback(limit: int = 20, offset: int = 0):
        return service.feedback(limit, offset)

    @app.post("/api/v1/feedback")
    async def submit(request: Request):
        body, key = await read_submission(request)
        return await run_in_threadpool(service.create, body, key)

    @app.get("/api/v1/notifications")
    def notifications(limit: int = 20, offset: int = 0):
        return service.notifications(limit, offset)

    @app.post("/api/v1/notifications/{identifier}/read")
    def read(identifier: str):
        return service.read(identifier)

    @app.post("/api/v1/notifications/read-all")
    def read_all():
        return service.read()


def add_admin_support_routes(app: FastAPI, service: Support):
    @app.get("/api/v1/admin/feedback")
    def inbox(limit: int = 20, offset: int = 0, status: str | None = None, type: str | None = None):
        return service.feedback(limit, offset, admin=True, status=status, kind=type)

    @app.get("/api/v1/admin/feedback/recipients")
    def recipients(limit: int = 20, offset: int = 0):
        return service.recipients(limit, offset)

    @app.post("/api/v1/admin/feedback/{identifier}/reply")
    async def reply(identifier: str, request: Request):
        body, key = await read_submission(request)
        return await run_in_threadpool(service.create, body, key, action="reply", feedback_id=identifier)

    @app.post("/api/v1/admin/feedback/{identifier}/close")
    def close(identifier: str):
        return service.close(identifier, True)

    @app.post("/api/v1/admin/feedback/{identifier}/reopen")
    def reopen(identifier: str):
        return service.close(identifier, False)

    @app.get("/api/v1/admin/notifications")
    def sent(limit: int = 20, offset: int = 0):
        return service.sent(limit, offset)

    @app.post("/api/v1/admin/notifications")
    async def announce(request: Request):
        body, key = await read_submission(request)
        return await run_in_threadpool(service.create, body, key, action="announce")

    @app.delete("/api/v1/admin/notifications/{identifier}")
    def withdraw(identifier: str):
        return service.withdraw(identifier)
