"""Application composition and Telegram long-poll runner."""

from __future__ import annotations

import logging
import os
import time

from .config import Settings
from .question_bank import load_question_bank
from .service import QuizBot
from .storage import Database
from .telegram_api import TelegramClient

log = logging.getLogger(__name__)


def main() -> None:
    settings = Settings.from_environment()
    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    if not settings.token:
        raise SystemExit("Set TELEGRAM_BOT_TOKEN in the local .env file first.")
    if not settings.bank_path.exists():
        raise SystemExit(f"Question bank not found: {settings.bank_path}")

    catalog = load_question_bank(settings.bank_path, settings.pack_dir, settings.quiz_length)
    database = Database(settings.db_path)
    database.initialize(settings.admin_id)
    telegram = TelegramClient(settings.token, settings.poll_seconds + 15)
    bot = QuizBot(settings, database, telegram, catalog)
    log.info(
        "Loaded %d questions: %d complete quiz batches and %d pending questions. Starting long polling.",
        len(catalog.questions), len(catalog.batches), catalog.pending_count,
    )
    offset = database.offset_get()

    while True:
        try:
            updates = telegram.get_updates(offset, settings.poll_seconds)
            for update in updates:
                try:
                    try:
                        previous_count = len(bot.catalog.questions)
                        bot.catalog = load_question_bank(
                            settings.bank_path, settings.pack_dir, settings.quiz_length
                        )
                        if len(bot.catalog.questions) != previous_count:
                            log.info(
                                "Reloaded corpus: %d questions, %d complete batches, %d pending.",
                                len(bot.catalog.questions), len(bot.catalog.batches), bot.catalog.pending_count,
                            )
                    except Exception:
                        log.exception("Could not reload question packs; keeping the last valid catalog.")
                    bot.handle_update(update)
                except Exception as exc:
                    log.exception("Could not process update %s", update.get("update_id"))
                    bot.report_error(update, int(update["update_id"]), exc)
                offset = int(update["update_id"]) + 1
                database.offset_set(offset)
        except KeyboardInterrupt:
            log.info("Bot stopped.")
            return
        except Exception:
            log.exception("Polling failed; retrying in five seconds.")
            time.sleep(5)
