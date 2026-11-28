import sqlite3
import tempfile
import unittest
from pathlib import Path

from clerkship_bot.storage import Database


class StorageTests(unittest.TestCase):
    def test_initialize_migrates_existing_database_and_preserves_progress(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "bot.sqlite3"
            connection = sqlite3.connect(path)
            try:
                connection.executescript(
                    """
                    CREATE TABLE sessions(
                        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
                        status TEXT NOT NULL, created_at TEXT NOT NULL, finished_at TEXT,
                        score INTEGER NOT NULL DEFAULT 0, total INTEGER NOT NULL
                    );
                    INSERT INTO sessions(user_id, status, created_at, total)
                    VALUES (42, 'complete', '2025-01-01', 8);
                    """
                )
            finally:
                connection.close()
            Database(path).initialize(admin_id="99")
            connection = sqlite3.connect(path)
            try:
                columns = {row[1] for row in connection.execute("PRAGMA table_info(sessions)")}
                session = connection.execute("SELECT user_id, batch_no FROM sessions").fetchone()
                admin = connection.execute("SELECT allowed FROM users WHERE user_id=99").fetchone()
            finally:
                connection.close()
            self.assertIn("batch_no", columns)
            self.assertIn("next_prompt", columns)
            self.assertEqual(session, (42, 0))
            self.assertEqual(admin, (1,))


if __name__ == "__main__":
    unittest.main()
