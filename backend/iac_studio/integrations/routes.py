"""Administrators can inspect MCP connectivity and explicitly verify AWS identity."""

from fastapi import FastAPI, Request
from ..contracts import RequestError


def add_integration_routes(app: FastAPI, engine):
    def administrator(request):
        if request.state.role != "admin":
            raise RequestError(
                403,
                "ADMIN_REQUIRED",
                "This operation is available to workspace administrators.",
            )

    @app.get("/api/v1/integrations/mcp", tags=["Integrations"])
    def mcp_status(request: Request):
        administrator(request)
        return engine.knowledge_status()

    @app.get("/api/v1/integrations/mcp/aws-identity", tags=["Integrations"])
    def aws_identity(request: Request):
        administrator(request)
        return engine.aws_identity()
