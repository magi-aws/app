import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from iac_studio import __main__ as web_main


class EnvironmentTests(unittest.TestCase):
    def test_backend_loads_dotenv_and_preserves_exported_values(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".env").write_text(
                "IAC_LLM_PROVIDER=deepseek\n"
                "DEEPSEEK_API_KEY=local-test-key\n"
                "IAC_VALIDATION=catalog\n"
                "IAC_DATABASE=from-dotenv.sqlite\n"
                "IAC_API_TOKEN=file-token\n",
                encoding="utf-8",
            )
            observed = {}

            def create_app(*_args, host, admin_frontend):
                observed.update({key: os.getenv(key) for key in (
                    "IAC_LLM_PROVIDER", "DEEPSEEK_API_KEY", "IAC_API_TOKEN",
                )})

            with (
                patch.dict("os.environ", {"IAC_API_TOKEN": "exported-token"}, clear=True),
                patch.object(web_main, "__file__", str(root / "iac_studio" / "__main__.py")),
                patch("sys.argv", ["iac_studio", "--api-only"]),
                patch.object(web_main, "create_web_app", side_effect=create_app) as factory,
                patch.object(web_main, "serve") as serve,
            ):
                web_main.main()
            factory.assert_called_once_with(Path("from-dotenv.sqlite"), None, host="127.0.0.1", admin_frontend=None)
            serve.assert_awaited_once_with(None, "127.0.0.1", 8000, None)
            self.assertEqual("deepseek", observed["IAC_LLM_PROVIDER"])
            self.assertEqual("local-test-key", observed["DEEPSEEK_API_KEY"])
            self.assertEqual("exported-token", observed["IAC_API_TOKEN"])
