import io
import json
import logging
import unittest
from unittest.mock import patch

from clerkship_bot.telegram_api import TelegramClient


class FakeResponse:
    def __init__(self, payload: dict):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")


class TelegramApiTests(unittest.TestCase):
    def test_successful_call_logs_safe_duration_without_payload(self) -> None:
        client = TelegramClient("secret-token", timeout=1)
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        logger = logging.getLogger("clerkship_bot.telegram_api")
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        try:
            with patch("urllib.request.urlopen", return_value=FakeResponse({"ok": True, "result": {}})):
                client.call("getMe", {"chat_id": 123, "text": "private text"})
        finally:
            logger.removeHandler(handler)

        output = stream.getvalue()
        self.assertIn("telegram_api method=getMe outcome=ok", output)
        self.assertIn("duration_ms=", output)
        self.assertNotIn("secret-token", output)
        self.assertNotIn("private text", output)


if __name__ == "__main__":
    unittest.main()
