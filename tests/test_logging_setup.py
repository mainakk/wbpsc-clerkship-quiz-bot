import io
import logging
import tempfile
import unittest
from pathlib import Path

from clerkship_bot.config import Settings
from clerkship_bot.logging_setup import configure_logging


class LoggingSetupTests(unittest.TestCase):
    def test_debug_records_are_file_only_and_warnings_reach_console(self) -> None:
        root = logging.getLogger()
        original_handlers = root.handlers[:]
        original_level = root.level
        stream = io.StringIO()
        with tempfile.TemporaryDirectory() as temp_dir:
            log_path = Path(temp_dir) / "bot.log"
            settings = Settings(
                token="",
                admin_id="",
                bank_path=Path("bank.json"),
                pack_dir=Path("packs"),
                db_path=Path("state.sqlite3"),
                log_level="DEBUG",
                console_log_level="WARNING",
                log_file=log_path,
            )
            try:
                configure_logging(settings, console_stream=stream)
                logger = logging.getLogger("logging-test")
                logger.debug("debug diagnostic")
                logger.warning("warning diagnostic")
                try:
                    raise RuntimeError("private diagnostic detail")
                except RuntimeError:
                    logger.exception("exception diagnostic")
                for handler in root.handlers:
                    handler.flush()

                self.assertNotIn("debug diagnostic", stream.getvalue())
                self.assertIn("warning diagnostic", stream.getvalue())
                self.assertIn("exception diagnostic", stream.getvalue())
                self.assertNotIn("Traceback", stream.getvalue())
                self.assertNotIn("private diagnostic detail", stream.getvalue())
                contents = log_path.read_text(encoding="utf-8")
                self.assertIn("debug diagnostic", contents)
                self.assertIn("warning diagnostic", contents)
                self.assertIn("Traceback", contents)
                self.assertIn("private diagnostic detail", contents)
            finally:
                for handler in root.handlers[:]:
                    if getattr(handler, "_clerkship_bot_handler", False):
                        root.removeHandler(handler)
                        handler.close()
                for handler in original_handlers:
                    root.addHandler(handler)
                root.setLevel(original_level)
