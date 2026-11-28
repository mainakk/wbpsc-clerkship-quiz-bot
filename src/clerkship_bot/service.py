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
            help_text = (
                "WBPSC Clerkship Practice Bot\n\n"
                f"/next - start your next {self.settings.quiz_length}-question batch\n"
                "/goto <number> - revisit an unlocked batch\n"
                "/history - show the available batch range and your progress\n"
                "/previous - move back one batch\n"
                "/stats - see your practice totals\n"
                "/cancel - cancel an open set\n"
                "/myid - show your Telegram ID\n"
                "/help - show this menu\n\n"
                "Choose an option for each question, change selections if needed, then press Submit batch. "
                "Answers and explanations appear after submission."
            )
            if self._admin(user_id):
                help_text += ("\n\nAdmin: /admin_history <ID>, /admin_next <ID>, "
                              "/admin_previous <ID>, /admin_goto <ID> <number>")
            self.telegram.send_message(chat_id, help_text)
            return
        if command.startswith("/admin_"):
            if not self._admin(user_id):
                self.telegram.send_message(chat_id, "Admin-only command.")
                return
            self.handle_admin_command(chat_id, user_id, command, args)
            return
        if not self._allowed(user_id):
            self.telegram.send_message(chat_id, f"Access is not enabled yet. Send your ID ({user_id}) to the bot owner.")
        elif command == "/next":
            self.start_next(chat_id, user_id)
        elif command == "/goto":
            self.start_numbered_batch(chat_id, user_id, args)
        elif command == "/history":
            self.list_batches(chat_id, user_id)
        elif command == "/previous":
            self.go_previous(chat_id, user_id)
        elif command == "/cancel":
            self.cancel_set(chat_id, user_id)
        elif command == "/stats":
            self.show_stats(chat_id, user_id)
        else:
            self.telegram.send_message(chat_id, "Use /next, /goto <number>, /history, /previous, /stats, or /help.")

    def start_next(self, chat_id: int, user_id: int) -> int | None:
        if self.database.has_active_session(user_id):
            self.telegram.send_message(chat_id, "You already have a batch in progress. Answer the current question or use /cancel.")
            return None
        if not self.catalog.batches:
            pending = self.catalog.pending_count
            self.telegram.send_message(
                chat_id,
                f"No complete {self.settings.quiz_length}-question batch is available yet. {pending} question(s) are waiting for "
                f"{self.settings.quiz_length - pending} more.",
            )
            return None
        current, highest = self._progress(user_id)
        next_batch = next_practice_batch_number(current if current < highest else highest, self.catalog.batches)
        if next_batch is None:
            self.telegram.send_message(chat_id, "There is no later complete batch available yet. Use /history to check the range.")
            return None
        self._save_progress(user_id, next_batch, max(highest, next_batch))
        return next_batch if self.start_batch(chat_id, user_id, next_batch) else None

    def _progress(self, user_id: int) -> tuple[int, int]:
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT current_batch, highest_unlocked_batch FROM learner_progress WHERE user_id=?",
                (user_id,),
            ).fetchone()
        return (int(row["current_batch"]), int(row["highest_unlocked_batch"])) if row else (0, 0)

    def _save_progress(self, user_id: int, current: int, highest: int) -> None:
        with self.database.connect() as conn:
            conn.execute(
                """INSERT INTO learner_progress(user_id, current_batch, highest_unlocked_batch)
                   VALUES (?, ?, ?)
                   ON CONFLICT(user_id) DO UPDATE SET
                   current_batch=excluded.current_batch,
                   highest_unlocked_batch=MAX(learner_progress.highest_unlocked_batch, excluded.highest_unlocked_batch)""",
                (user_id, current, highest),
            )

    def _approved_target(self, target_id: int) -> bool:
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT allowed FROM users WHERE user_id=?", (target_id,)
            ).fetchone()
        return bool(row and row["allowed"])

    def _log_admin_action(
        self, actor_id: int, target_id: int, command: str,
        outcome: str, batch_no: int | None = None,
    ) -> None:
        with self.database.connect() as conn:
            conn.execute(
                "INSERT INTO admin_actions(actor_user_id, target_user_id, command, batch_no, outcome, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (actor_id, target_id, command, batch_no, outcome, utc_now()),
            )

    def handle_admin_command(self, admin_chat_id: int, actor_id: int, command: str, args: list[str]) -> None:
        expected = 2 if command == "/admin_goto" else 1
        if len(args) != expected or not args[0].isdigit() or (expected == 2 and not args[1].isdigit()):
            usage = "/admin_goto <telegram-ID> <batch-number>" if expected == 2 else f"{command} <telegram-ID>"
            self.telegram.send_message(admin_chat_id, f"Use {usage}.")
            return
        target_id = int(args[0])
        requested_batch = int(args[1]) if expected == 2 else None
        if not self._approved_target(target_id):
            self._log_admin_action(actor_id, target_id, command, "target_not_approved", requested_batch)
            self.telegram.send_message(admin_chat_id, f"Telegram user {target_id} is not an approved learner.")
            return

        if command == "/admin_history":
            current, highest = self._progress(target_id)
            with self.database.connect() as conn:
                completed = conn.execute(
                    "SELECT COUNT(*) FROM sessions WHERE user_id=? AND status='complete'", (target_id,)
                ).fetchone()[0]
            active = self.database.has_active_session(target_id)
            self._log_admin_action(actor_id, target_id, command, "viewed")
            current_text = str(current) if current else "not started"
            history = f"[1, {highest}]" if highest else "none"
            self.telegram.send_message(
                admin_chat_id,
                f"Learner {target_id}: current batch {current_text}; unlocked history {history}; "
                f"completed sessions {completed}; active batch {'yes' if active else 'no'}.",
            )
            return

        if command == "/admin_next":
            started_batch = self.start_next(target_id, target_id)
        elif command == "/admin_previous":
            started_batch = self.go_previous(target_id, target_id)
        elif command == "/admin_goto":
            started_batch = self.start_numbered_batch(target_id, target_id, [str(requested_batch)])
        else:
            self.telegram.send_message(admin_chat_id, "Unknown admin command. Use /help for the admin command list.")
            return

        outcome = "started" if started_batch is not None else "not_started"
        self._log_admin_action(actor_id, target_id, command, outcome, started_batch or requested_batch)
        if started_batch is not None:
            self.telegram.send_message(
                admin_chat_id,
                f"Started Batch {started_batch} for learner {target_id}; the quiz was sent to their Telegram chat.",
            )
        else:
            self.telegram.send_message(
                admin_chat_id,
                f"No batch was started for learner {target_id}. Check their bot chat for the reason.",
            )

    def start_numbered_batch(self, chat_id: int, user_id: int, args: list[str]) -> int | None:
        if len(args) != 1 or not args[0].isdigit():
            self.telegram.send_message(chat_id, "Use /goto followed by a number, for example /goto 2. See /history.")
            return None
        batch_no = int(args[0])
        if batch_no not in self.catalog.batches:
            self.telegram.send_message(chat_id, f"Batch {batch_no} is not available. Use /history to see the current range.")
            return None
        if self.database.has_active_session(user_id):
            self.telegram.send_message(chat_id, "You already have a batch in progress. Answer it or use /cancel first.")
            return None
        current, highest = self._progress(user_id)
        if batch_no > highest:
            if highest:
                text = (f"Batch {batch_no} is still ahead. You can jump only within unlocked history [1, {highest}]. "
                        f"Use /next to open Batch {highest + 1}.")
            else:
                text = f"Batch {batch_no} is still ahead. No batches are unlocked yet; use /next to open Batch 1."
            self.telegram.send_message(chat_id, text)
            return None
        self._save_progress(user_id, batch_no, highest)
        return batch_no if self.start_batch(chat_id, user_id, batch_no) else None

    def list_batches(self, chat_id: int, user_id: int) -> None:
        maximum = max(self.catalog.batches, default=0)
        if maximum:
            lines = [f"Available batch numbers: [1, {maximum}] ({maximum} batches, {self.settings.quiz_length} questions each)."]
        else:
            lines = ["Available batch numbers: none yet."]
        current, highest = self._progress(user_id)
        if highest:
            lines.append(f"Unlocked history: [1, {highest}]. Current batch: {current}.")
        else:
            lines.append("Unlocked history: none yet. Use /next to open Batch 1.")
        pending = self.catalog.pending_count
        if pending:
            lines.append(
                f"Pending questions: {pending}; {self.settings.quiz_length - pending} more will form the next full batch."
            )
        lines.append("Use /goto <number> to revisit unlocked history, /next to advance one batch, or /previous to step back.")
        self.telegram.send_message(chat_id, "\n".join(lines))

    def go_previous(self, chat_id: int, user_id: int) -> int | None:
        if self.database.has_active_session(user_id):
            self.telegram.send_message(chat_id, "Finish the current batch or use /cancel before moving back.")
            return None
        current, highest = self._progress(user_id)
        if current <= 1:
            self.telegram.send_message(chat_id, "You are at the first batch. Use /next to begin or continue.")
            return None
        previous = current - 1
        self._save_progress(user_id, previous, highest)
        return previous if self.start_batch(chat_id, user_id, previous) else None

    def start_batch(self, chat_id: int, user_id: int, batch_no: int, selected: list[dict[str, Any]] | None = None) -> bool:
        if self.database.has_active_session(user_id):
            self.telegram.send_message(chat_id, "You already have a batch in progress. Answer the current question or use /cancel.")
            return False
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
            return False
        label = f"Batch {batch_no}" if batch_no else "Previous set"
        self.telegram.send_message(chat_id, f"Starting {label}: {len(selected)} questions. Answer them in order.")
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
                        f"the bot will form new {self.settings.quiz_length}-question batches automatically.",
                    )
                except Exception:
                    log.exception("Could not send low-bank notice to admin")
        self.send_batch_questions(chat_id, session_id)
        return True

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

    def send_question(self, chat_id: int, session_id: int, position: int) -> None:
        with self.database.connect() as conn:
            session = conn.execute(
                "SELECT total, status, batch_no FROM sessions WHERE id=?", (session_id,)
            ).fetchone()
            rows = conn.execute(
                "SELECT question_id, draft FROM session_questions WHERE session_id=? ORDER BY position",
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
            f"{source_line}{batch_label} | "
            f"{position + 1}/{session['total']} | "
            f"{question['section']} - {question['topic']}\n\n{question['prompt']}"
        )
        draft = rows[position]["draft"]
        keyboard = self._answer_keyboard(question, session_id, position, draft)
        self.telegram.send_message(chat_id, text, {"inline_keyboard": keyboard})

    @staticmethod
    def _answer_keyboard(
        question: dict[str, Any], session_id: int, position: int, draft: str | None,
    ) -> list[list[dict[str, str]]]:
        return [
            [{
                "text": ((f"✅ {letter}) " if letter == draft else f"{letter}) ") + option)[:64],
                "callback_data": f"d:{session_id}:{position}:{letter}",
            }]
            for letter, option in question["options"].items()
        ]

    def _answer_callback(self, callback_id: str, text: str) -> None:
        try:
            self.telegram.answer_callback(callback_id, text)
        except Exception:
            log.exception("Could not acknowledge Telegram callback %s", callback_id)

    def _mark_draft_answer(
        self, chat_id: int, message_id: int | None, session_id: int, position: int, selected: str,
    ) -> None:
        if message_id is None:
            return
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT question_id FROM session_questions WHERE session_id=? AND position=?",
                (session_id, position),
            ).fetchone()
        question = self.catalog.by_id.get(row["question_id"]) if row else None
        if not question:
            return
        keyboard = [
            [{
                "text": ((f"✅ {letter}) " if letter == selected else f"{letter}) ") + option)[:64],
                "callback_data": f"d:{session_id}:{position}:{letter}",
            }]
            for letter, option in question["options"].items()
        ]
        try:
            self.telegram.edit_message_reply_markup(chat_id, message_id, {"inline_keyboard": keyboard})
        except Exception:
            log.exception(
                "Could not mark selected answer for session %s position %s", session_id, position,
            )

    def send_batch_questions(self, chat_id: int, session_id: int) -> None:
        """Preload every question in the batch so answers need no follow-up send."""
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT total FROM sessions WHERE id=? AND status='active'", (session_id,)
            ).fetchone()
        if not row:
            return
        for position in range(int(row["total"])):
            self.send_question(chat_id, session_id, position)
        self.telegram.send_message(
            chat_id,
            f"When you have selected all {row['total']} answers, press Submit batch. "
            "You can change selections before submitting.",
            {"inline_keyboard": [[{"text": "Submit batch", "callback_data": f"s:{session_id}"}]]},
        )

    def resume_active_sessions(self) -> int:
        """Re-send active private-chat batches after a process restart."""
        resumed = 0
        for session_id, user_id, batch_no, _total in self.database.active_sessions():
            if not self._allowed(user_id):
                log.warning("Skipping restart recovery for inactive learner %s, session %s", user_id, session_id)
                continue
            try:
                label = f"Batch {batch_no}" if batch_no else "your previous set"
                self.telegram.send_message(
                    user_id,
                    f"The bot restarted while {label} was in progress. Resending it so you can continue.",
                )
                self.send_batch_questions(user_id, session_id)
                resumed += 1
            except Exception:
                log.exception("Could not resume session %s for learner %s after restart", session_id, user_id)
        return resumed

    def handle_callback(self, callback: dict[str, Any]) -> None:
        callback_id = callback["id"]
        user = callback.get("from", {})
        message = callback.get("message", {})
        chat = message.get("chat", {})
        data = callback.get("data", "")
        if not user or chat.get("type") != "private":
            self._answer_callback(callback_id, "Use the bot in a private chat.")
            return
        user_id = int(user["id"])
        if not self._allowed(user_id):
            self._answer_callback(callback_id, "Access is not enabled.")
            return
        parts = data.split(":")
        try:
            prefix = parts[0]
            if prefix == "s" and len(parts) == 2:
                self.submit_batch(int(chat["id"]), user_id, callback_id, int(parts[1]))
                return
            if prefix == "n" and len(parts) == 3 and parts[2] in {"yes", "no"}:
                self.handle_next_prompt(
                    int(chat["id"]), user_id, callback_id, message.get("message_id"),
                    int(parts[1]), parts[2],
                )
                return
            if prefix not in {"a", "d"} or len(parts) != 4:
                raise ValueError
            session_id, position = int(parts[1]), int(parts[2])
            letter = parts[3]
        except (KeyError, TypeError, ValueError):
            self._answer_callback(callback_id, "This button is no longer valid.")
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
                self._answer_callback(callback_id, "Already answered or closed.")
                return
            question = self.catalog.by_id.get(item["question_id"])
            if not question or letter not in question["options"]:
                self._answer_callback(callback_id, "Invalid choice.")
                return
            conn.execute(
                "UPDATE session_questions SET draft=? WHERE session_id=? AND position=?",
                (letter, session_id, position),
            )
        self._answer_callback(callback_id, f"Draft selected: {letter}")
        self._mark_draft_answer(int(chat["id"]), message.get("message_id"), session_id, position, letter)

    def submit_batch(self, chat_id: int, user_id: int, callback_id: str, session_id: int) -> None:
        with self.database.connect() as conn:
            session = conn.execute(
                "SELECT * FROM sessions WHERE id=? AND user_id=?", (session_id, user_id)
            ).fetchone()
            rows = conn.execute(
                "SELECT position, question_id, draft FROM session_questions "
                "WHERE session_id=? ORDER BY position", (session_id,),
            ).fetchall()
            if not session or session["status"] != "active" or not rows:
                self._answer_callback(callback_id, "This batch is already submitted or closed.")
                return
            missing = [int(row["position"]) + 1 for row in rows if not row["draft"]]
            if missing:
                self._answer_callback(callback_id, "Select an answer for every question first.")
                self.telegram.send_message(
                    chat_id,
                    "Still unanswered: " + ", ".join(str(position) for position in missing) + ".",
                )
                return
            score = 0
            for row in rows:
                question = self.catalog.by_id.get(row["question_id"])
                if not question:
                    log.error("Question %s is missing while submitting session %s", row["question_id"], session_id)
                    self._answer_callback(callback_id, "This batch is temporarily unavailable.")
                    return
                selected = str(row["draft"])
                correct = int(selected == question["answer"])
                score += correct
                conn.execute(
                    "UPDATE session_questions SET selected=?, is_correct=? "
                    "WHERE session_id=? AND position=?",
                    (selected, correct, session_id, row["position"]),
                )
                conn.execute(
                    "INSERT INTO attempts(user_id, question_id, is_correct, attempted_at) VALUES (?, ?, ?, ?)",
                    (user_id, row["question_id"], correct, utc_now()),
                )
            total = int(session["total"])
            conn.execute("UPDATE sessions SET score=? WHERE id=?", (score, session_id))
        self._answer_callback(callback_id, "Batch submitted.")
        self.finish_set(chat_id, session_id, score, total)

    def finish_set(self, chat_id: int, session_id: int, score: int, total: int) -> None:
        with self.database.connect() as conn:
            conn.execute(
                "UPDATE sessions SET status='complete', finished_at=?, next_prompt='pending' WHERE id=?",
                (utc_now(), session_id),
            )
            session = conn.execute("SELECT user_id, batch_no FROM sessions WHERE id=?", (session_id,)).fetchone()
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
            self.telegram.send_message(
                chat_id,
                chunk + "\n\nShall we go to the next batch?",
                {"inline_keyboard": [[
                    {"text": "Yes", "callback_data": f"n:{session_id}:yes"},
                    {"text": "No", "callback_data": f"n:{session_id}:no"},
                ]]},
            )

    def handle_next_prompt(
        self, chat_id: int, user_id: int, callback_id: str, message_id: int | None,
        session_id: int, choice: str,
    ) -> None:
        with self.database.connect() as conn:
            session = conn.execute(
                "SELECT user_id, status, next_prompt FROM sessions WHERE id=?", (session_id,)
            ).fetchone()
            if (
                not session or int(session["user_id"]) != user_id
                or session["status"] != "complete" or session["next_prompt"] != "pending"
            ):
                self._answer_callback(callback_id, "This prompt is no longer active.")
                return
            conn.execute(
                "UPDATE sessions SET next_prompt=? WHERE id=? AND next_prompt='pending'",
                (choice, session_id),
            )

        self._answer_callback(callback_id, "Opening the next batch..." if choice == "yes" else "Okay.")
        if message_id is not None:
            try:
                self.telegram.edit_message_reply_markup(chat_id, message_id, {"inline_keyboard": []})
            except Exception:
                log.exception("Could not close next-batch prompt for session %s", session_id)
        if choice == "yes":
            self.start_next(chat_id, user_id)
        else:
            self.telegram.send_message(chat_id, "Okay. Use /next whenever you are ready.")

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
