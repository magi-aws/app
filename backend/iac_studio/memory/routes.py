"""An authenticated user can view, update, disable and clear only their own memory."""

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from ..http import read_submission


def add_memory_routes(app: FastAPI, memory):
    @app.get("/api/v1/me/memory", tags=["Memory"])
    def get_memory():
        return memory.get()

    @app.post("/api/v1/me/memory", tags=["Memory"])
    async def save_memory(request: Request):
        body, _ = await read_submission(request)
        return await run_in_threadpool(memory.save, body)

    @app.post("/api/v1/me/memory/clear", tags=["Memory"])
    async def clear_memory(request: Request):
        body, _ = await read_submission(request)
        return await run_in_threadpool(memory.clear, body)
