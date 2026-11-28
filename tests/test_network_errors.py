import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

from llm.client import AIStudioClient, AIStudioError


class NetworkErrorTest(unittest.TestCase):
    def test_connection_error_becomes_user_friendly_aistudio_error(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            client = AIStudioClient(
                api_key="test-key",
                cache_dir=Path(temp_dir),
                timeout=1,
            )
            with patch(
                "llm.client.requests.post",
                side_effect=requests.ConnectionError("[WinError 10013] denied"),
            ):
                with self.assertRaisesRegex(
                    AIStudioError,
                    "Не удалось подключиться к AI Studio",
                ):
                    client.complete_json(
                        "Тестовый диалог",
                        {"type": "object"},
                        cache_key="network-error",
                        force=True,
                    )


if __name__ == "__main__":
    unittest.main()
