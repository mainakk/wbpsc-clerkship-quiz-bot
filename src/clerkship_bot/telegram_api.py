"""Small Telegram Bot API client implemented with the Python standard library."""

from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.request
from typing import Any

log = logging.getLogger(__name__)


class TelegramNetworkError(RuntimeError):
    """A transport failure that the application can retry safely."""


class TelegramClient:
    def __init__(self, token: str, timeout: int = 40):
        self.api_root = f"https://api.telegram.org/bot{token}"
        self.timeout = timeout

    def call(self, method: str, payload: dict[str, Any]) -> Any:
        started = time.perf_counter()
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            f"{self.api_root}/{method}", data=body,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            elapsed_ms = (time.perf_counter() - started) * 1000
            description = ""
            try:
                error_body = json.loads(exc.read().decode("utf-8"))
                description = str(error_body.get("description", "")).lower()
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                pass
            if (
                method == "answerCallbackQuery"
                and exc.code == 400
                and ("query is too old" in description or "query id is invalid" in description)
            ):
                log.info(
                    "telegram_api method=%s outcome=stale_callback duration_ms=%.1f",
                    method, elapsed_ms,
                )
                return None
            log.warning(
                "telegram_api method=%s outcome=http_error status=%s duration_ms=%.1f",
                method, exc.code, elapsed_ms,
            )
            raise RuntimeError(f"Telegram HTTP error {exc.code} in {method}") from exc
        except TimeoutError as exc:
            elapsed_ms = (time.perf_counter() - started) * 1000
            log.warning("telegram_api method=%s outcome=network_timeout duration_ms=%.1f", method, elapsed_ms)
            raise TelegramNetworkError(f"Telegram request timed out in {method}") from exc
        except (urllib.error.URLError, OSError) as exc:
            elapsed_ms = (time.perf_counter() - started) * 1000
            log.warning("telegram_api method=%s outcome=network_error duration_ms=%.1f", method, elapsed_ms)
            raise TelegramNetworkError(f"Telegram network request failed in {method}") from exc
        elapsed_ms = (time.perf_counter() - started) * 1000
        if not result.get("ok"):
            log.warning("telegram_api method=%s outcome=api_error duration_ms=%.1f", method, elapsed_ms)
            raise RuntimeError(f"Telegram API error in {method}: {result}")
        log.log(
            logging.DEBUG if method == "getUpdates" else logging.INFO,
            "telegram_api method=%s outcome=ok duration_ms=%.1f", method, elapsed_ms,
        )
        return result.get("result")

    def send_message(self, chat_id: int, text: str, markup: dict[str, Any] | None = None) -> None:
        payload: dict[str, Any] = {"chat_id": chat_id, "text": text}
        if markup is not None:
            payload["reply_markup"] = markup
        self.call("sendMessage", payload)

    def answer_callback(self, callback_id: str, text: str) -> None:
        self.call("answerCallbackQuery", {"callback_query_id": callback_id, "text": text})

    def edit_message_reply_markup(self, chat_id: int, message_id: int, markup: dict[str, Any]) -> None:
        self.call(
            "editMessageReplyMarkup",
            {"chat_id": chat_id, "message_id": message_id, "reply_markup": markup},
        )

    def get_updates(self, offset: int | None, timeout: int) -> list[dict[str, Any]]:
        payload: dict[str, Any] = {
            "timeout": timeout,
            "allowed_updates": ["message", "callback_query"],
        }
        if offset is not None:
            payload["offset"] = offset
        return self.call("getUpdates", payload) or []
