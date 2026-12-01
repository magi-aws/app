"""Verified identity propagated through one request and its threadpool calls."""

from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True)
class Actor:
    id: str | None = None
    role: str = "admin"


current_actor: ContextVar[Actor] = ContextVar("iac_actor", default=Actor())
