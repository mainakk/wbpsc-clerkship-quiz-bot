import io
import json
import logging
import unittest
import urllib.error
from unittest.mock import patch

from clerkship_bot.telegram_api import TelegramClient, TelegramNetworkError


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

    def test_idle_poll_success_is_debug_noise(self) -> None:
        client = TelegramClient("secret-token", timeout=1)
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        logger = logging.getLogger("clerkship_bot.telegram_api")
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        try:
            with patch("urllib.request.urlopen", return_value=FakeResponse({"ok": True, "result": []})):
                client.get_updates(None, 25)
        finally:
            logger.removeHandler(handler)

        self.assertEqual(stream.getvalue(), "")

    def test_read_timeout_is_classified_as_retryable_network_failure(self) -> None:
        client = TelegramClient("secret-token", timeout=1)
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        logger = logging.getLogger("clerkship_bot.telegram_api")
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        try:
            with patch("urllib.request.urlopen", side_effect=TimeoutError()):
                with self.assertRaisesRegex(TelegramNetworkError, "timed out in getUpdates"):
                    client.get_updates(None, 25)
        finally:
            logger.removeHandler(handler)

        self.assertIn("outcome=network_timeout", stream.getvalue())

    def test_stale_callback_http_400_is_logged_without_raising(self) -> None:
        client = TelegramClient("secret-token", timeout=1)
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        logger = logging.getLogger("clerkship_bot.telegram_api")
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        error = urllib.error.HTTPError(
            "https://api.telegram.org", 400, "Bad Request", {},
            io.BytesIO(b'{"ok":false,"description":"Bad Request: query is too old"}'),
        )
        try:
            with patch("urllib.request.urlopen", side_effect=error):
                result = client.answer_callback("expired", "Draft selected: A")
        finally:
            logger.removeHandler(handler)

        self.assertIsNone(result)
        self.assertIn("outcome=stale_callback", stream.getvalue())

    def test_other_http_400_is_still_an_error(self) -> None:
        client = TelegramClient("secret-token", timeout=1)
        error = urllib.error.HTTPError(
            "https://api.telegram.org", 400, "Bad Request", {},
            io.BytesIO(b'{"ok":false,"description":"Bad Request: malformed request"}'),
        )
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(RuntimeError, "Telegram HTTP error 400 in answerCallbackQuery"):
                client.answer_callback("callback", "Draft selected: A")


if __name__ == "__main__":
    unittest.main()
