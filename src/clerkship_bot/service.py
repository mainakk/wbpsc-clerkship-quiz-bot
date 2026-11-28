"""Quiz rules and Telegram command handling."""

from __future__ import annotations

import hashlib
import logging
from typing import Any

from .config import Settings
from .question_bank import QuestionCatalog, next_practice_batch_number
from .storage import Database, utc_now
from .telegram_api import TelegramClient

log = logging.getLogger(__name__)


class QuizBot:
    def __init__(
        self, settings: Settings, database: Database,
        telegram: TelegramClient, catalog: QuestionCatalog,
    ):
        self.settings = settings
        self.database = database
        self.telegram = telegram
        self.catalog = catalog

    def _admin(self, user_id: int) -> bool:
        return self.settings.admin_id.isdigit() and user_id == int(self.settings.admin_id)

    def _allowed(self, user_id: int) -> bool:
        return self.database.is_allowed(user_id, self.settings.admin_id)

    @staticmethod
    def _command_parts(text: str) -> tuple[str, list[str]]:
        parts = text.strip().split()
        return (parts[0].split("@", 1)[0].lower(), parts[1:]) if parts else ("", [])

    def handle_message(self, message: dict[str, Any]) -> None:
        chat, user, text = message.get("chat", {}), message.get("from", {}), message.get("text", "")
        if chat.get("type") != "private" or not user or not text:
            return
        self.database.ensure_user(user)
        user_id, chat_id = int(user["id"]), int(chat["id"])
        command, args = self._command_parts(text)

        if command in ("/id", "/myid"):
            self.telegram.send_message(chat_id, f"Your Telegram user ID is {user_id}.")
            return
        if command == "/allow":
            if not self._admin(user_id):
                self.telegram.send_message(chat_id, "Only the bot owner can approve a user.")
            elif not args or not args[0].isdigit():
                self.telegram.send_message(chat_id, "Use /allow followed by the learner's numeric Telegram ID.")
            else:
                self.database.approve(int(args[0]))
                self.telegram.send_message(chat_id, f"Access enabled for Telegram user {args[0]}.")
            return
        if command in ("/start", "/help"):
            if not self._allowed(user_id):
                self.telegram.send_message(chat_id, f"Access is not enabled yet. Send your ID ({user_id}) to the bot owner.")
                return
            self.telegram.send_message(
                chat_id,
                "WBPSC Clerkship Practice Bot\n\n"
                "/next - start your next 8-question batch\n"
                "/batch <number> - jump to a numbered batch\n"
                "/batches - show the available batch-number range\n"
                "/previous - repeat your last completed batch\n"
                "/stats - see your practice totals\n"
                "/cancel - cancel an open set\n"
                "/myid - show your Telegram ID\n"
                "/help - show this menu\n\n"
                "Choose an option button for each question. Answers and explanations appear at the end.",
            )
            return
        if not self._allowed(user_id):
            self.telegram.send_message(chat_id, f"Access is not enabled yet. Send your ID ({user_id}) to the bot owner.")
        elif command == "/next":
            self.start_next(chat_id, user_id)
        elif command == "/batch":
            self.start_numbered_batch(chat_id, user_id, args)
        elif command == "/batches":
            self.list_batches(chat_id)
        elif command == "/previous":
            self.repeat_previous(chat_id, user_id)
        elif command == "/cancel":
            self.cancel_set(chat_id, user_id)
        elif command == "/stats":
            self.show_stats(chat_id, user_id)
        else:
            self.telegram.send_message(chat_id, "Use /next, /batch <number>, /batches, /previous, /stats, or /help.")

    def start_next(self, chat_id: int, user_id: int) -> None:
        if not self.catalog.batches:
            pending = self.catalog.pending_count
            self.telegram.send_message(
                chat_id,
                f"No complete 8-question batch is available yet. {pending} question(s) are waiting for "
                f"{self.settings.quiz_length - pending} more.",
            )
            return
        next_batch = next_practice_batch_number(self._last_completed_batch(user_id), self.catalog.batches)
        if next_batch is None:
            return
        self.start_batch(chat_id, user_id, next_batch)

    def _last_completed_batch(self, user_id: int) -> int:
        with self.database.connect() as conn:
            previous = conn.execute(
                "SELECT batch_no FROM sessions WHERE user_id=? AND status='complete' AND batch_no>0 "
                "ORDER BY id DESC LIMIT 1", (user_id,),
            ).fetchone()
        return int(previous["batch_no"]) if previous else 0

    def start_numbered_batch(self, chat_id: int, user_id: int, args: list[str]) -> None:
        if len(args) != 1 or not args[0].isdigit():
            self.telegram.send_message(chat_id, "Use /batch followed by a number, for example /batch 2. See /batches.")
            return
        batch_no = int(args[0])
        if batch_no not in self.catalog.batches:
            self.telegram.send_message(chat_id, f"Batch {batch_no} is not available. Use /batches to see the current range.")
            return
        self.start_batch(chat_id, user_id, batch_no)

    def list_batches(self, chat_id: int) -> None:
        maximum = max(self.catalog.batches, default=0)
        if maximum:
            lines = [f"Available batch numbers: [1, {maximum}] ({maximum} batches, {self.settings.quiz_length} questions each)."]
        else:
            lines = ["Available batch numbers: none yet."]
        pending = self.catalog.pending_count
        if pending:
            lines.append(
                f"Pending questions: {pending}; {self.settings.quiz_length - pending} more will form the next full batch."
            )
        lines.append("Use /batch <number> to jump, /next for your next batch, or /previous to retry the last completed batch.")
        self.telegram.send_message(chat_id, "\n".join(lines))

    def start_batch(self, chat_id: int, user_id: int, batch_no: int, selected: list[dict[str, Any]] | None = None) -> None:
        if self.database.has_active_session(user_id):
            self.telegram.send_message(chat_id, "You already have a batch in progress. Answer the current question or use /cancel.")
            return
        selected = selected or self.catalog.batches[batch_no]
        attempted: set[str]
        with self.database.connect() as conn:
            attempted = {row[0] for row in conn.execute(
                "SELECT DISTINCT question_id FROM attempts WHERE user_id=?", (user_id,)
            ).fetchall()}
        remaining = sum(1 for question in self.catalog.questions if str(question["id"]) not in attempted)
        question_ids = [str(question["id"]) for question in selected]
        session_id = self.database.create_session(user_id, question_ids, batch_no)
        if session_id is None:
            self.telegram.send_message(chat_id, "You already have a batch in progress. Answer it or use /cancel.")
            return
        label = f"Batch {batch_no}" if batch_no else "Previous set"
        self.telegram.send_message(chat_id, f"Starting {label}: {len(selected)} questions, one at a time.")
        if remaining <= self.settings.low_bank_threshold:
            self.telegram.send_message(
                chat_id,
                f"You have {remaining} questions in the bank that you haven't answered yet. The bot may repeat questions soon.",
            )
            if self._claim_low_bank_notice(user_id):
                try:
                    self.telegram.send_message(
                        int(self.settings.admin_id),
                        f"Question bank is running low for learner {user_id}: {remaining} unanswered questions remain. "
                        "Ask Codex to prepare the next question pack and save it under data/question_packs/; "
                        "the bot will form new 8-question batches automatically.",
                    )
                except Exception:
                    log.exception("Could not send low-bank notice to admin")
        self.send_question(chat_id, session_id, 0)

    def _claim_low_bank_notice(self, user_id: int) -> bool:
        digest = hashlib.sha256(
            "\n".join(sorted(str(q["id"]) for q in self.catalog.questions)).encode("utf-8")
        ).hexdigest()[:12]
        key = f"low_bank_notice:{user_id}:{digest}"
        with self.database.connect() as conn:
            if conn.execute("SELECT 1 FROM meta WHERE key=?", (key,)).fetchone():
                return False
            conn.execute("INSERT INTO meta(key, value) VALUES (?, ?)", (key, utc_now()))
        return self.settings.admin_id.isdigit()

    def repeat_previous(self, chat_id: int, user_id: int) -> None:
        with self.database.connect() as conn:
            previous = conn.execute(
                "SELECT id, batch_no FROM sessions WHERE user_id=? AND status='complete' ORDER BY id DESC LIMIT 1",
                (user_id,),
            ).fetchone()
            rows = conn.execute(
                "SELECT question_id FROM session_questions WHERE session_id=? ORDER BY position",
                (previous["id"],),
            ).fetchall() if previous else []
        if not previous or not rows:
            self.telegram.send_message(chat_id, "No completed batch to repeat yet. Use /next or /batch <number> first.")
            return
        question_ids = [row["question_id"] for row in rows]
        if any(question_id not in self.catalog.by_id for question_id in question_ids):
            self.telegram.send_message(chat_id, "That batch's questions are no longer available in the loaded question packs.")
            return
        batch_no = int(previous["batch_no"])
        selected = [self.catalog.by_id[question_id] for question_id in question_ids]
        self.start_batch(chat_id, user_id, batch_no, selected)

    def send_question(self, chat_id: int, session_id: int, position: int) -> None:
        with self.database.connect() as conn:
            session = conn.execute(
                "SELECT total, status, batch_no FROM sessions WHERE id=?", (session_id,)
            ).fetchone()
            rows = conn.execute(
                "SELECT question_id FROM session_questions WHERE session_id=? ORDER BY position",
                (session_id,),
            ).fetchall()
        if not session or session["status"] != "active" or position >= len(rows):
            return
        questions = [self.catalog.by_id[row["question_id"]] for row in rows]
        question = questions[position]
        sources = {item.get("source", "Source not recorded") for item in questions}
        if len(sources) == 1:
            source_line = f"Source: {next(iter(sources))}\n" if position == 0 else ""
        else:
            source_line = f"Source: {question.get('source', 'Source not recorded')}\n"
        batch_label = f"Batch {session['batch_no']}" if session["batch_no"] else "Previous set"
        text = (
            f"{batch_label} | "
            f"{position + 1}/{session['total']} | "
            f"{question['section']} - {question['topic']}\n{source_line}\n{question['prompt']}"
        )
        keyboard = [
            [{"text": f"{letter}) {option}"[:64], "callback_data": f"a:{session_id}:{position}:{letter}"}]
            for letter, option in question["options"].items()
        ]
        self.telegram.send_message(chat_id, text, {"inline_keyboard": keyboard})

    def handle_callback(self, callback: dict[str, Any]) -> None:
        callback_id = callback["id"]
        user = callback.get("from", {})
        message = callback.get("message", {})
        chat = message.get("chat", {})
        data = callback.get("data", "")
        if not user or chat.get("type") != "private":
            self.telegram.answer_callback(callback_id, "Use the bot in a private chat.")
            return
        user_id = int(user["id"])
        if not self._allowed(user_id):
            self.telegram.answer_callback(callback_id, "Access is not enabled.")
            return
        try:
            prefix, session_text, position_text, letter = data.split(":")
            if prefix != "a":
                raise ValueError
            session_id, position = int(session_text), int(position_text)
        except ValueError:
            self.telegram.answer_callback(callback_id, "This button is no longer valid.")
            return

        with self.database.connect() as conn:
            session = conn.execute(
                "SELECT * FROM sessions WHERE id=? AND user_id=?", (session_id, user_id)
            ).fetchone()
            item = conn.execute(
                "SELECT * FROM session_questions WHERE session_id=? AND position=?",
                (session_id, position),
            ).fetchone()
            if not session or session["status"] != "active" or not item or item["selected"] is not None:
                self.telegram.answer_callback(callback_id, "Already answered or closed.")
                return
            answered = conn.execute(
                "SELECT COUNT(*) FROM session_questions WHERE session_id=? AND selected IS NOT NULL",
                (session_id,),
            ).fetchone()[0]
            if position != answered:
                self.telegram.answer_callback(callback_id, "Please answer the current question.")
                return
            question = self.catalog.by_id.get(item["question_id"])
            if not question or letter not in question["options"]:
                self.telegram.answer_callback(callback_id, "Invalid choice.")
                return
            correct = int(letter == question["answer"])
            conn.execute(
                "UPDATE session_questions SET selected=?, is_correct=? WHERE session_id=? AND position=?",
                (letter, correct, session_id, position),
            )
            conn.execute("UPDATE sessions SET score=score+? WHERE id=?", (correct, session_id))
            conn.execute(
                "INSERT INTO attempts(user_id, question_id, is_correct, attempted_at) VALUES (?, ?, ?, ?)",
                (user_id, item["question_id"], correct, utc_now()),
            )
            answered += 1
            total, score = int(session["total"]), int(session["score"]) + correct
        self.telegram.answer_callback(callback_id, "Answer recorded.")
        if answered < total:
            self.telegram.send_message(int(chat["id"]), f"Recorded ({answered}/{total}).")
            self.send_question(int(chat["id"]), session_id, answered)
        else:
            self.finish_set(int(chat["id"]), session_id, score, total)

    def finish_set(self, chat_id: int, session_id: int, score: int, total: int) -> None:
        with self.database.connect() as conn:
            conn.execute(
                "UPDATE sessions SET status='complete', finished_at=? WHERE id=?",
                (utc_now(), session_id),
            )
            session = conn.execute("SELECT batch_no FROM sessions WHERE id=?", (session_id,)).fetchone()
            rows = conn.execute(
                "SELECT position, question_id, selected, is_correct FROM session_questions "
                "WHERE session_id=? ORDER BY position", (session_id,),
            ).fetchall()
        batch_label = f"Batch {session['batch_no']}" if session["batch_no"] else "Previous set"
        lines = [f"{batch_label} complete: {score}/{total} correct."]
        for row in rows:
            question = self.catalog.by_id[row["question_id"]]
            answer = question["answer"]
            mark = "Correct" if row["is_correct"] else "Not quite"
            lines.append(
                f"{row['position'] + 1}. {mark}. Your answer: {row['selected']}; "
                f"correct: {answer}) {question['options'][answer]}\n{question['explanation']}"
            )
        chunk = ""
        for line in lines:
            if len(chunk) + len(line) + 2 > 3900:
                self.telegram.send_message(chat_id, chunk)
                chunk = ""
            chunk += ("\n\n" if chunk else "") + line
        if chunk:
            self.telegram.send_message(chat_id, chunk)

    def cancel_set(self, chat_id: int, user_id: int) -> None:
        with self.database.connect() as conn:
            session = conn.execute(
                "SELECT id FROM sessions WHERE user_id=? AND status='active' ORDER BY id DESC LIMIT 1",
                (user_id,),
            ).fetchone()
            if session:
                conn.execute(
                    "UPDATE sessions SET status='cancelled', finished_at=? WHERE id=?",
                    (utc_now(), session["id"]),
                )
        self.telegram.send_message(
            chat_id,
            "Batch cancelled. Previously submitted answers remain in your history." if session
            else "You don't have a batch in progress.",
        )

    def show_stats(self, chat_id: int, user_id: int) -> None:
        with self.database.connect() as conn:
            totals = conn.execute(
                "SELECT COUNT(*) AS attempts, COALESCE(SUM(is_correct),0) AS correct "
                "FROM attempts WHERE user_id=?", (user_id,),
            ).fetchone()
            rounds = conn.execute(
                "SELECT COUNT(*) AS n FROM sessions WHERE user_id=? AND status='complete'", (user_id,)
            ).fetchone()["n"]
        accuracy = 100 * totals["correct"] / totals["attempts"] if totals["attempts"] else 0
        self.telegram.send_message(
            chat_id,
            f"Completed batches: {rounds}\nQuestions answered: {totals['attempts']}\n"
            f"Correct: {totals['correct']}\nAccuracy: {accuracy:.1f}%",
        )

    def handle_update(self, update: dict[str, Any]) -> None:
        if "message" in update:
            self.handle_message(update["message"])
        elif "callback_query" in update:
            self.handle_callback(update["callback_query"])

    def report_error(self, update: dict[str, Any], reference: int, error: Exception) -> None:
        """Send safe user/admin notices; detailed tracebacks stay in the local console."""
        message = update.get("message") or update.get("callback_query", {}).get("message", {})
        chat = message.get("chat", {})
        user = update.get("message", {}).get("from") or update.get("callback_query", {}).get("from", {})
        user_id = int(user["id"]) if user and str(user.get("id", "")).isdigit() else None
        if chat.get("type") == "private" and user_id != (int(self.settings.admin_id) if self.settings.admin_id.isdigit() else None):
            try:
                self.telegram.send_message(
                    int(chat["id"]),
                    "I ran into a problem handling that action. It may not have been saved. "
                    f"Please contact the bot owner and share reference {reference}.",
                )
            except Exception:
                log.exception("Could not send learner error notice for update %s", reference)
        if self.settings.admin_id.isdigit():
            try:
                self.telegram.send_message(
                    int(self.settings.admin_id),
                    f"The bot encountered an error on Telegram update {reference} "
                    f"({type(error).__name__}) for learner {user_id or 'unknown'}. Check the VS Code terminal running the bot; "
                    "it contains the traceback. The learner was given this reference number.",
                )
            except Exception:
                log.exception("Could not send admin error notice for update %s", reference)
