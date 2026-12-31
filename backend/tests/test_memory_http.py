"""Real HTTP identity boundaries and account-memory persistence across app restart."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from iac_studio.web import create_web_app
from test_auth import identity_server
from test_engine_integration import call, serve
from test_workflow_context import REQUEST


class MemoryHTTPTests(unittest.TestCase):
    def test_verified_accounts_manage_only_their_own_memory_and_resume_saved_project(
        self,
    ):
        with (
            identity_server() as (identity, _),
            tempfile.TemporaryDirectory() as directory,
            patch.dict(
                os.environ,
                {
                    "IAC_AUTH_PROVIDER": "supabase",
                    "IAC_SUPABASE_URL": identity,
                    "IAC_SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test",
                    "IAC_ENGINE_MODE": "disabled",
                    "IAC_LLM_PROVIDER": "fixture",
                },
                clear=True,
            ),
        ):
            path = Path(directory) / "app.sqlite"
            app = create_web_app(path, None)
            with serve(app) as base, serve(app.state.admin) as admin:
                self.assertEqual(401, call(base, "/api/v1/me/memory", token="")[0])
                saved = call(
                    base,
                    "/api/v1/me/memory",
                    {
                        "expected_version": 0,
                        "enabled": True,
                        "preferences": {
                            "preferred_language": "vi",
                            "project_context": REQUEST,
                        },
                    },
                    token="alice",
                )
                self.assertEqual(200, saved[0])
                for account in ["bob", "admin"]:
                    self.assertEqual(
                        {},
                        call(base, "/api/v1/me/memory", token=account)[1][
                            "preferences"
                        ],
                    )
                self.assertEqual(
                    400,
                    call(
                        base,
                        "/api/v1/me/memory",
                        {
                            "owner_id": "alice",
                            "expected_version": 0,
                            "enabled": True,
                            "preferences": {},
                        },
                        token="bob",
                    )[0],
                )
                status, value = call(
                    base,
                    "/api/v1/conversations",
                    {"text": "Tiếp tục dự án đã lưu."},
                    token="alice",
                )
                self.assertEqual(200, status)
                self.assertEqual(REQUEST, value["brief"]["objective"])
                self.assertIsNone(value["run"])
                conversation = "/api/v1/conversations/" + value["conversation_id"]
                self.assertEqual(404, call(base, conversation, token="bob")[0])
                report = call(admin, "/api/v1/operations", token="admin")[1]
                self.assertNotIn("GitHub Actions", json.dumps(report))
            with serve(create_web_app(path, None)) as base:
                self.assertEqual(
                    REQUEST,
                    call(base, "/api/v1/me/memory", token="alice")[1]["preferences"][
                        "project_context"
                    ],
                )
                self.assertEqual(
                    REQUEST,
                    call(base, conversation, token="alice")[1]["brief"]["objective"],
                )
                self.assertEqual(
                    200,
                    call(
                        base,
                        "/api/v1/me/memory/clear",
                        {"expected_version": 1},
                        token="alice",
                    )[0],
                )
                self.assertEqual(
                    {}, call(base, "/api/v1/me/memory", token="alice")[1]["preferences"]
                )
                self.assertEqual(
                    409,
                    call(
                        base,
                        "/api/v1/me/memory",
                        {
                            "expected_version": 1,
                            "enabled": True,
                            "preferences": {"project_context": "stale"},
                        },
                        token="alice",
                    )[0],
                )
