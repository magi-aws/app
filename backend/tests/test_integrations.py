"""Only workspace administrators can query MCP status or AWS identity."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from iac_studio.web import create_web_app
from test_engine_integration import call, serve


class IntegrationAccessTests(unittest.TestCase):
    def test_admin_required_for_status_and_explicit_aws_check(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict(
                os.environ,
                {
                    "IAC_ENGINE_MODE": "disabled",
                    "IAC_AUTH_PROVIDER": "disabled",
                    "IAC_API_TOKEN": "app-test-token",
                    "IAC_ADMIN_API_TOKEN": "admin-only-token",
                },
                clear=True,
            ),
        ):
            app = create_web_app(Path(directory) / "app.sqlite", None)
            engine = app.state.engine
            with (
                patch.object(
                    engine, "knowledge_status", return_value={"checks": []}
                ) as status,
                patch.object(
                    engine,
                    "aws_identity",
                    return_value={
                        "verified": True,
                        "identity": {"Account": "123456789012"},
                    },
                ) as identity,
            ):
                with serve(app.state.admin) as base:
                    for path in [
                        "/api/v1/integrations/mcp",
                        "/api/v1/integrations/mcp/aws-identity",
                    ]:
                        self.assertEqual(401, call(base, path, token="")[0])
                        self.assertEqual(403, call(base, path)[0])
                    status.assert_not_called()
                    identity.assert_not_called()
                    self.assertEqual(
                        200,
                        call(
                            base, "/api/v1/integrations/mcp", token="admin-only-token"
                        )[0],
                    )
                    identity.assert_not_called()
                    self.assertTrue(
                        call(
                            base,
                            "/api/v1/integrations/mcp/aws-identity",
                            token="admin-only-token",
                        )[1]["verified"]
                    )
