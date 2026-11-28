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
        self.edits: list[tuple[int, int, dict]] = []
        self.events: list[str] = []
        self.callback_messages: list[tuple[str, str]] = []

    def send_message(self, chat_id: int, text: str, markup: dict | None = None) -> None:
        self.messages.append((chat_id, text, markup))

    def answer_callback(self, callback_id: str, text: str) -> None:
        self.events.append("answer_callback")
        self.callback_messages.append((callback_id, text))

    def edit_message_reply_markup(self, chat_id: int, message_id: int, markup: dict) -> None:
        self.events.append("edit_message_reply_markup")
        self.edits.append((chat_id, message_id, markup))


class QuizServiceTests(unittest.TestCase):
    def make_bot(self, root: Path, total: int = 24, quiz_length: int = 8):
        questions = [question(number) for number in range(1, total + 1)]
        catalog = QuestionCatalog(
            questions=questions,
            by_id={item["id"]: item for item in questions},
            batches=make_practice_batches(questions, quiz_length=quiz_length),
            pending_count=total % quiz_length,
        )
        settings = Settings(
            token="test-token", admin_id="100", bank_path=root / "bank.json",
            pack_dir=root / "packs", db_path=root / "state.sqlite3", quiz_length=quiz_length,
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
            self.handle(bot, "/history")
            output = telegram.messages[-1][1]
            self.assertIn("[1, 6]", output)
            self.assertIn("2; 6 more", output)

    def test_old_navigation_commands_are_not_aliases(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            bot, _, telegram = self.make_bot(Path(temp))
            self.handle(bot, "/batches")
            self.assertIn("/goto", telegram.messages[-1][1])
            self.assertNotIn("/batches", telegram.messages[-1][1])
            self.handle(bot, "/batch 1")
            self.assertIn("/goto", telegram.messages[-1][1])
            self.assertNotIn("/batch", telegram.messages[-1][1])

    def test_numbered_batch_sends_fixed_questions_with_batch_and_source_labels(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            bot, database, telegram = self.make_bot(Path(temp))
            self.handle(bot, "/goto 2")
            self.assertIn("No batches are unlocked", telegram.messages[-1][1])
            self.handle(bot, "/next")
            self.handle(bot, "/cancel")
            self.handle(bot, "/goto 2")
            self.assertIn("Use /next to open Batch 2", telegram.messages[-1][1])
            self.handle(bot, "/next")
            self.handle(bot, "/cancel")
            self.handle(bot, "/goto 2")
            with database.connect() as connection:
                rows = connection.execute(
                    "SELECT question_id FROM session_questions "
                    "WHERE session_id=(SELECT MAX(id) FROM sessions) ORDER BY position"
                ).fetchall()
            self.assertEqual([row["question_id"] for row in rows], [f"Q{n:03}" for n in range(9, 17)])
            prompt = next(message[1] for message in telegram.messages if "Question 9?" in message[1])
            self.assertTrue(prompt.startswith("Source: sample.pdf\nBatch 2 | 1/8"))

    def test_start_preloads_every_question_in_the_batch(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            bot, _, telegram = self.make_bot(Path(temp))
            self.handle(bot, "/next")

            prompts = [text for _, text, markup in telegram.messages if markup and " | " in text]
            self.assertEqual(len(prompts), 8)
            self.assertTrue(any("Question 1?" in text for text in prompts))
            self.assertTrue(any("Question 8?" in text for text in prompts))

    def test_configured_batch_size_changes_preload_count(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            bot, _, telegram = self.make_bot(Path(temp), total=10, quiz_length=5)
            self.handle(bot, "/next")

            prompts = [text for _, text, markup in telegram.messages if markup and " | " in text]
            self.assertEqual(len(prompts), 5)
            self.assertTrue(all("/5 |" in text for text in prompts))

    def test_selected_answer_is_marked_on_the_question_keyboard(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            bot, _, telegram = self.make_bot(Path(temp))
            self.handle(bot, "/next")

            bot.handle_callback({
                "id": "callback-1",
                "from": {"id": 100},
                "message": {"chat": {"id": 100, "type": "private"}, "message_id": 501},
                "data": "d:1:0:B",
            })

            self.assertEqual(len(telegram.edits), 1)
            self.assertEqual(telegram.events, ["answer_callback", "edit_message_reply_markup"])
            markup = telegram.edits[0][2]
            labels = [row[0]["text"] for row in markup["inline_keyboard"]]
            self.assertTrue(labels[1].startswith("✅ B)"))
            self.assertFalse(labels[0].startswith("✅"))

    def test_draft_answers_can_switch_before_batch_submission(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            bot, database, telegram = self.make_bot(Path(temp), total=2, quiz_length=2)
            self.handle(bot, "/next")

            for letter in ("A", "B"):
                bot.handle_callback({
                    "id": f"callback-{letter}",
                    "from": {"id": 100},
                    "message": {"chat": {"id": 100, "type": "private"}, "message_id": 501},
                    "data": f"d:1:0:{letter}",
                })
            with database.connect() as connection:
                row = connection.execute(
                    "SELECT draft, selected FROM session_questions WHERE session_id=1 AND position=0"
                ).fetchone()
            self.assertEqual((row["draft"], row["selected"]), ("B", None))

            bot.handle_callback({
                "id": "callback-submit",
                "from": {"id": 100},
                "message": {"chat": {"id": 100, "type": "private"}, "message_id": 502},
                "data": "s:1",
            })
            self.assertIn("Still unanswered: 2", telegram.messages[-1][1])

            bot.handle_callback({
                "id": "callback-second",
                "from": {"id": 100},
                "message": {"chat": {"id": 100, "type": "private"}, "message_id": 503},
                "data": "d:1:1:A",
            })
            bot.handle_callback({
                "id": "callback-submit-again",
                "from": {"id": 100},
                "message": {"chat": {"id": 100, "type": "private"}, "message_id": 504},
                "data": "s:1",
            })
            with database.connect() as connection:
                session = connection.execute("SELECT status, score FROM sessions WHERE id=1").fetchone()
                selected = connection.execute(
                    "SELECT position, selected FROM session_questions WHERE session_id=1 ORDER BY position"
                ).fetchall()
            self.assertEqual((session["status"], session["score"]), ("complete", 1))
            self.assertEqual([(row["position"], row["selected"]) for row in selected], [(0, "B"), (1, "A")])

    def test_completed_batch_offers_next_and_yes_advances_once(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            bot, database, telegram = self.make_bot(Path(temp), total=4, quiz_length=2)
            self.handle(bot, "/next")
            for position in range(2):
                bot.handle_callback({
                    "id": f"callback-answer-{position}",
                    "from": {"id": 100},
                    "message": {"chat": {"id": 100, "type": "private"}, "message_id": 500 + position},
                    "data": f"d:1:{position}:A",
                })
            bot.handle_callback({
                "id": "callback-submit",
                "from": {"id": 100},
                "message": {"chat": {"id": 100, "type": "private"}, "message_id": 502},
                "data": "s:1",
            })

            result = telegram.messages[-1]
            self.assertIn("Shall we go to the next batch?", result[1])
            self.assertEqual(
                result[2]["inline_keyboard"][0][0]["callback_data"], "n:1:yes"
            )
            self.assertEqual(
                result[2]["inline_keyboard"][0][1]["callback_data"], "n:1:no"
            )

            bot.handle_callback({
                "id": "callback-next-yes",
                "from": {"id": 100},
                "message": {"chat": {"id": 100, "type": "private"}, "message_id": 503},
                "data": "n:1:yes",
            })
            bot.handle_callback({
                "id": "callback-next-yes-duplicate",
                "from": {"id": 100},
                "message": {"chat": {"id": 100, "type": "private"}, "message_id": 503},
                "data": "n:1:yes",
            })

            with database.connect() as connection:
                sessions = connection.execute(
                    "SELECT id, status, batch_no, next_prompt FROM sessions ORDER BY id"
                ).fetchall()
            self.assertEqual(
                [(row["id"], row["status"], row["batch_no"], row["next_prompt"]) for row in sessions],
                [(1, "complete", 1, "yes"), (2, "active", 2, "none")],
            )
            self.assertEqual(telegram.edits[-1][2], {"inline_keyboard": []})
            self.assertIn(("callback-next-yes-duplicate", "This prompt is no longer active."), telegram.callback_messages)

    def test_completed_batch_no_keeps_learner_at_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            bot, database, telegram = self.make_bot(Path(temp), total=2, quiz_length=2)
            self.handle(bot, "/next")
            for position in range(2):
                bot.handle_callback({
                    "id": f"callback-answer-{position}",
                    "from": {"id": 100},
                    "message": {"chat": {"id": 100, "type": "private"}, "message_id": 600 + position},
                    "data": f"d:1:{position}:A",
                })
            bot.handle_callback({
                "id": "callback-submit",
                "from": {"id": 100},
                "message": {"chat": {"id": 100, "type": "private"}, "message_id": 602},
                "data": "s:1",
            })
            bot.handle_callback({
                "id": "callback-next-no",
                "from": {"id": 100},
                "message": {"chat": {"id": 100, "type": "private"}, "message_id": 603},
                "data": "n:1:no",
            })

            with database.connect() as connection:
                progress = connection.execute(
                    "SELECT current_batch, highest_unlocked_batch FROM learner_progress WHERE user_id=100"
                ).fetchone()
                session_count = connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
            self.assertEqual((progress["current_batch"], progress["highest_unlocked_batch"]), (1, 1))
            self.assertEqual(session_count, 1)
            self.assertIn("Use /next whenever you are ready.", telegram.messages[-1][1])

    def test_restart_resends_active_batch_and_preserves_answered_position(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bot, database, first_telegram = self.make_bot(root)
            self.handle(bot, "/next")
            bot.handle_callback({
                "id": "callback-1",
                "from": {"id": 100},
                "message": {"chat": {"id": 100, "type": "private"}, "message_id": 501},
                "data": "d:1:0:B",
            })

            restarted_bot, _, restarted_telegram = self.make_bot(root)
            self.assertEqual(restarted_bot.resume_active_sessions(), 1)
            self.assertTrue(any("restarted" in text for _, text, _ in restarted_telegram.messages))
            self.assertEqual(sum(markup is not None for _, _, markup in restarted_telegram.messages), 9)

            restarted_bot.handle_callback({
                "id": "callback-2",
                "from": {"id": 100},
                "message": {"chat": {"id": 100, "type": "private"}, "message_id": 502},
                "data": "d:1:1:A",
            })
            with database.connect() as connection:
                selected = connection.execute(
                    "SELECT position, draft FROM session_questions WHERE session_id=1 AND draft IS NOT NULL "
                    "ORDER BY position"
                ).fetchall()
            self.assertEqual([(row["position"], row["draft"]) for row in selected], [(0, "B"), (1, "A")])

    def test_next_advances_and_previous_moves_back_within_history(self) -> None:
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
            self.assertEqual(replay_ids, first_ids)
            self.assertTrue(any("Starting Batch 2" in message[1] for message in telegram.messages))
            self.assertTrue(any("Starting Batch 1" in message[1] for message in telegram.messages))

    def test_admin_commands_operate_on_target_checkpoint_and_are_audited(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            bot, database, telegram = self.make_bot(Path(temp))
            database.approve(222)

            self.handle(bot, "/admin_history 222")
            self.assertIn("not started", telegram.messages[-1][1])
            self.handle(bot, "/admin_goto 222 2")
            target_messages = [text for chat_id, text, _ in telegram.messages if chat_id == 222]
            self.assertTrue(any("No batches are unlocked" in text for text in target_messages))

            self.handle(bot, "/admin_next 222")
            with database.connect() as connection:
                first = connection.execute(
                    "SELECT id, user_id, batch_no FROM sessions ORDER BY id DESC LIMIT 1"
                ).fetchone()
                connection.execute("UPDATE sessions SET status='complete' WHERE id=?", (first["id"],))

            self.handle(bot, "/admin_next 222")
            with database.connect() as connection:
                second = connection.execute(
                    "SELECT user_id, batch_no FROM sessions ORDER BY id DESC LIMIT 1"
                ).fetchone()
                actions = connection.execute(
                    "SELECT actor_user_id, target_user_id, command, outcome FROM admin_actions ORDER BY id"
                ).fetchall()

            self.assertEqual((second["user_id"], second["batch_no"]), (222, 2))
            self.assertTrue(all(row["actor_user_id"] == 100 and row["target_user_id"] == 222 for row in actions))
            self.assertIn("/admin_history", [row["command"] for row in actions])
            self.assertTrue(any("Started Batch 2 for learner 222" in message[1] for message in telegram.messages))

    def test_non_admin_cannot_use_admin_commands(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            bot, database, telegram = self.make_bot(Path(temp))
            database.approve(222)

            self.handle(bot, "/admin_next 100", user_id=222)

            self.assertEqual(telegram.messages[-1][1], "Admin-only command.")
            with database.connect() as connection:
                sessions = connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
                actions = connection.execute("SELECT COUNT(*) FROM admin_actions").fetchone()[0]
            self.assertEqual(sessions, 0)
            self.assertEqual(actions, 0)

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
