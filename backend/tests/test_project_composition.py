import asyncio
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from iac_studio.web import create_web_app


class ProjectCompositionTests(unittest.TestCase):
    def test_studio_composes_the_core_project_api(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            "IAC_LLM_PROVIDER": "fixture", "IAC_VALIDATION": "catalog", "IAC_WORKFLOW": "python",
        }, clear=True):
            app = create_web_app(Path(directory) / "test.sqlite", None)

            async def inspect():
                async with app.router.lifespan_context(app):
                    schema = app.openapi()
                    self.assertIn("/api/v1/projects", schema["paths"])
                    self.assertIn("/api/v1/projects/{project_id}/revisions", schema["paths"])

            asyncio.run(inspect())
