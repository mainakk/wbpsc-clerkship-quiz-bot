import tempfile
import unittest
from pathlib import Path

from clerkship_bot.config import Settings
from clerkship_bot.question_bank import QuestionCatalog, make_practice_batches
from clerkship_bot.service import QuizBot
from clerkship_bot.storage import Database


def question(number: int, source: str = "sample.pdf") -> dict:
    return {
        "id": f"Q{number:03}",
        "section": "English",
        "topic": "vocabulary",
        "prompt": f"Question {number}?",
        "options": {"A": "one", "B": "two", "C": "three", "D": "four"},
        "answer": "A",
        "explanation": "The correct choice is A.",
        "source": source,
    }


class FakeTelegram:
    def __init__(self):
        self.messages: list[tuple[int, str, dict | None]] = []

    def send_message(self, chat_id: int, text: str, markup: dict | None = None) -> None:
        self.messages.append((chat_id, text, markup))

    def answer_callback(self, callback_id: str, text: str) -> None:
        pass


class QuizServiceTests(unittest.TestCase):
    def make_bot(self, root: Path, total: int = 24):
        questions = [question(number) for number in range(1, total + 1)]
        catalog = QuestionCatalog(
            questions=questions,
            by_id={item["id"]: item for item in questions},
            batches=make_practice_batches(questions),
            pending_count=total % 8,
        )
        settings = Settings(
            token="test-token", admin_id="100", bank_path=root / "bank.json",
            pack_dir=root / "packs", db_path=root / "state.sqlite3",
        )
        database = Database(settings.db_path)
        database.initialize(settings.admin_id)
        telegram = FakeTelegram()
        return QuizBot(settings, database, telegram, catalog), database, telegram

    @staticmethod
    def handle(bot: QuizBot, command: str, user_id: int = 100) -> None:
        bot.handle_message({
            "chat": {"id": user_id, "type": "private"},
            "from": {"id": user_id, "first_name": "Admin"},
            "text": command,
        })

    def test_batch_list_uses_range_and_reports_pending_questions(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            bot, _, telegram = self.make_bot(Path(temp), total=50)
            self.handle(bot, "/batches")
            output = telegram.messages[-1][1]
            self.assertIn("[1, 6]", output)
            self.assertIn("2; 6 more", output)

    def test_numbered_batch_sends_fixed_questions_with_batch_and_source_labels(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            bot, database, telegram = self.make_bot(Path(temp))
            self.handle(bot, "/batch 2")
            with database.connect() as connection:
                rows = connection.execute(
                    "SELECT question_id FROM session_questions ORDER BY position"
                ).fetchall()
            self.assertEqual([row["question_id"] for row in rows], [f"Q{n:03}" for n in range(9, 17)])
            prompt = next(message[1] for message in telegram.messages if "Question 9?" in message[1])
            self.assertTrue(prompt.startswith("Batch 2 | 1/8"))
            self.assertIn("Source: sample.pdf", prompt)

    def test_next_advances_and_previous_replays_last_completed_batch(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            bot, database, telegram = self.make_bot(Path(temp))
            self.handle(bot, "/next")
            with database.connect() as connection:
                first_ids = [row[0] for row in connection.execute(
                    "SELECT question_id FROM session_questions WHERE session_id=1 ORDER BY position"
                )]
                connection.execute("UPDATE sessions SET status='complete' WHERE id=1")
            self.handle(bot, "/next")
            with database.connect() as connection:
                second_ids = [row[0] for row in connection.execute(
                    "SELECT question_id FROM session_questions WHERE session_id=2 ORDER BY position"
                )]
                connection.execute("UPDATE sessions SET status='complete' WHERE id=2")
            self.handle(bot, "/previous")
            with database.connect() as connection:
                replay_ids = [row[0] for row in connection.execute(
                    "SELECT question_id FROM session_questions WHERE session_id=3 ORDER BY position"
                )]
            self.assertEqual(first_ids, [f"Q{n:03}" for n in range(1, 9)])
            self.assertEqual(second_ids, [f"Q{n:03}" for n in range(9, 17)])
            self.assertEqual(replay_ids, second_ids)
            self.assertTrue(any("Starting Batch 2" in message[1] for message in telegram.messages))

    def test_update_error_notices_learner_and_admin_without_exposing_error_details(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            bot, _, telegram = self.make_bot(Path(temp))
            update = {
                "message": {
                    "chat": {"id": 222, "type": "private"},
                    "from": {"id": 222},
                }
            }

            bot.report_error(update, 9876, ValueError("private diagnostic text"))

            learner_notice = next(text for chat_id, text, _ in telegram.messages if chat_id == 222)
            admin_notice = next(text for chat_id, text, _ in telegram.messages if chat_id == 100)
            self.assertIn("contact the bot owner", learner_notice)
            self.assertIn("9876", learner_notice)
            self.assertIn("VS Code terminal", admin_notice)
            self.assertIn("ValueError", admin_notice)
            self.assertNotIn("private diagnostic text", learner_notice + admin_notice)


if __name__ == "__main__":
    unittest.main()
