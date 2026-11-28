from __future__ import annotations

import json
import hashlib
import logging
import os
import random
import re
import sqlite3
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parent


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_dotenv(ROOT / ".env")
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
ADMIN_ID = os.getenv("ADMIN_TELEGRAM_ID", "").strip()
BANK_PATH = Path(os.getenv("QUESTION_BANK_PATH", str(ROOT / "data" / "question_bank.json")))
BATCH_DIR = Path(os.getenv("QUESTION_BATCH_DIR", str(ROOT / "data" / "batches")))
DB_PATH = Path(os.getenv("BOT_DB_PATH", str(ROOT / "data" / "bot_state.sqlite3")))
API_ROOT = f"https://api.telegram.org/bot{TOKEN}"
POLL_SECONDS = 25
QUIZ_LENGTH = 8
LOW_BANK_THRESHOLD = 16
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("clerkship_bot")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def db() -> Iterator[sqlite3.Connection]:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS users(
                user_id INTEGER PRIMARY KEY, first_name TEXT NOT NULL DEFAULT '',
                username TEXT NOT NULL DEFAULT '', allowed INTEGER NOT NULL DEFAULT 0,
                joined_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions(
                id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
                status TEXT NOT NULL, created_at TEXT NOT NULL, finished_at TEXT,
                score INTEGER NOT NULL DEFAULT 0, total INTEGER NOT NULL,
                batch_no INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS session_questions(
                session_id INTEGER NOT NULL, position INTEGER NOT NULL, question_id TEXT NOT NULL,
                selected TEXT, is_correct INTEGER, PRIMARY KEY(session_id, position)
            );
            CREATE TABLE IF NOT EXISTS attempts(
                id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
                question_id TEXT NOT NULL, is_correct INTEGER NOT NULL, attempted_at TEXT NOT NULL
            );
            """
        )
        session_columns = {row["name"] for row in conn.execute("PRAGMA table_info(sessions)")}
        if "batch_no" not in session_columns:
            conn.execute("ALTER TABLE sessions ADD COLUMN batch_no INTEGER NOT NULL DEFAULT 0")
        if ADMIN_ID.isdigit():
            conn.execute(
                """INSERT INTO users(user_id, allowed, joined_at) VALUES (?, 1, ?)
                   ON CONFLICT(user_id) DO UPDATE SET allowed=1""",
                (int(ADMIN_ID), utc_now()),
            )


def load_bank(path: Path) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], dict[int, dict[str, Any]]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    questions = data.get("questions")
    if not isinstance(questions, list) or not questions:
        raise ValueError(f"No questions found in {path}")
    by_id: dict[str, dict[str, Any]] = {}
    accepted: list[dict[str, Any]] = []

    def validate(records: Any, source: Path) -> list[dict[str, Any]]:
        if not isinstance(records, list) or not records:
            raise ValueError(f"No questions found in {source}")
        checked: list[dict[str, Any]] = []
        ids: set[str] = set()
        for q in records:
            needed = ("id", "section", "topic", "prompt", "options", "answer", "explanation")
            if not isinstance(q, dict) or any(field not in q for field in needed):
                raise ValueError(f"Invalid question record in {source}: {q!r}")
            qid = str(q["id"])
            if qid in ids or not isinstance(q["options"], dict) or q["answer"] not in q["options"]:
                raise ValueError(f"Invalid or duplicate question ID/options in {source}: {qid}")
            ids.add(qid)
            checked.append(q)
        return checked

    base_questions = validate(questions, path)
    accepted.extend(base_questions)
    batches: dict[int, dict[str, Any]] = {
        1: {"title": data.get("title", "Starter question bank"), "questions": base_questions}
    }
    for batch_path in sorted(BATCH_DIR.glob("*.json")):
        try:
            match = re.fullmatch(r"batch_(\d+)", batch_path.stem, flags=re.IGNORECASE)
            if not match:
                raise ValueError("filename must use the format batch_NNN.json")
            batch_no = int(match.group(1))
            if batch_no <= 1 or batch_no in batches:
                raise ValueError(f"batch number {batch_no} is already in use")
            batch_data = json.loads(batch_path.read_text(encoding="utf-8"))
            batch_questions = validate(batch_data.get("questions"), batch_path)
            batch_ids = {str(q["id"]) for q in batch_questions}
            if batch_ids.intersection(str(q["id"]) for q in accepted):
                raise ValueError("question IDs already exist in the loaded bank")
            batches[batch_no] = {
                "title": batch_data.get("title", f"Question batch {batch_no}"),
                "questions": batch_questions,
            }
            accepted.extend(batch_questions)
        except (OSError, json.JSONDecodeError, ValueError, AttributeError) as exc:
            log.warning("Ignoring question batch %s: %s", batch_path.name, exc)
    for q in accepted:
        by_id[str(q["id"])] = q
    return accepted, by_id, batches


def api(method: str, payload: dict[str, Any]) -> Any:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        f"{API_ROOT}/{method}", data=body,
        headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=POLL_SECONDS + 15) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Telegram request failed: {exc}") from exc
    if not result.get("ok"):
        raise RuntimeError(f"Telegram API error in {method}: {result}")
    return result.get("result")


def send(chat_id: int, text: str, markup: dict[str, Any] | None = None) -> None:
    payload: dict[str, Any] = {"chat_id": chat_id, "text": text}
    if markup is not None:
        payload["reply_markup"] = markup
    api("sendMessage", payload)


def admin(user_id: int) -> bool:
    return ADMIN_ID.isdigit() and user_id == int(ADMIN_ID)


def ensure_user(user: dict[str, Any]) -> None:
    with db() as conn:
        conn.execute(
            """INSERT INTO users(user_id, first_name, username, allowed, joined_at)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(user_id) DO UPDATE SET
                 first_name=excluded.first_name, username=excluded.username""",
            (int(user["id"]), user.get("first_name", ""), user.get("username", ""),
             int(admin(int(user["id"]))), utc_now()),
        )


def is_allowed(user_id: int) -> bool:
    if admin(user_id):
        return True
    with db() as conn:
        row = conn.execute("SELECT allowed FROM users WHERE user_id=?", (user_id,)).fetchone()
    return bool(row and row["allowed"])


def approve(user_id: int) -> None:
    with db() as conn:
        conn.execute(
            """INSERT INTO users(user_id, allowed, joined_at) VALUES (?, 1, ?)
               ON CONFLICT(user_id) DO UPDATE SET allowed=1""",
            (user_id, utc_now()),
        )


def offset_get() -> int | None:
    with db() as conn:
        row = conn.execute("SELECT value FROM meta WHERE key='update_offset'").fetchone()
    return int(row["value"]) if row else None


def offset_set(value: int) -> None:
    with db() as conn:
        conn.execute(
            """INSERT INTO meta(key, value) VALUES ('update_offset', ?)
               ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
            (str(value),),
        )


def command_parts(text: str) -> tuple[str, list[str]]:
    parts = text.strip().split()
    return (parts[0].split("@", 1)[0].lower(), parts[1:]) if parts else ("", [])


def handle_message(
    message: dict[str, Any], questions: list[dict[str, Any]],
    by_id: dict[str, dict[str, Any]], batches: dict[int, dict[str, Any]],
) -> None:
    chat, user, text = message.get("chat", {}), message.get("from", {}), message.get("text", "")
    if chat.get("type") != "private" or not user or not text:
        return
    ensure_user(user)
    user_id, chat_id = int(user["id"]), int(chat["id"])
    command, args = command_parts(text)

    if command in ("/id", "/myid"):
        send(chat_id, f"Your Telegram user ID is {user_id}.")
        return
    if command == "/allow":
        if not admin(user_id):
            send(chat_id, "Only the bot owner can approve a user.")
        elif not args or not args[0].isdigit():
            send(chat_id, "Use /allow followed by the learner's numeric Telegram ID.")
        else:
            approve(int(args[0]))
            send(chat_id, f"Access enabled for Telegram user {args[0]}.")
        return
    if command in ("/start", "/help"):
        if not is_allowed(user_id):
            send(chat_id, f"Access is not enabled yet. Send your ID ({user_id}) to the bot owner.")
            return
        send(chat_id, "WBPSC Clerkship Practice Bot\n\n"
             "/next - start an 8-question mixed set\n"
             "/batch <number> - start a set from that batch\n"
             "/batches - list available question batches\n"
             "/previous - repeat your last completed set\n"
             "/stats - see your practice totals\n"
             "/cancel - cancel an open set\n"
             "/myid - show your Telegram ID\n"
             "/help - show this menu\n\n"
             "Choose an option button for each question. Answers and explanations appear at the end.")
        return
    if not is_allowed(user_id):
        send(chat_id, f"Access is not enabled yet. Send your ID ({user_id}) to the bot owner.")
    elif command == "/next":
        start_set(chat_id, user_id, questions, by_id)
    elif command == "/batch":
        if len(args) != 1 or not args[0].isdigit():
            send(chat_id, "Use /batch followed by a number, for example /batch 2. See /batches for the list.")
        else:
            batch_no = int(args[0])
            batch = batches.get(batch_no)
            if batch is None:
                send(chat_id, f"Batch {batch_no} is not available. Use /batches to see the current list.")
            else:
                start_set(chat_id, user_id, batch["questions"], by_id, batch_no=batch_no)
    elif command == "/batches":
        lines = ["Available question batches:"]
        for batch_no, batch in sorted(batches.items()):
            lines.append(f"Batch {batch_no}: {batch['title']} ({len(batch['questions'])} questions)")
        lines.append("\nUse /batch <number> to practice one batch, or /next for a mixed set from all batches.")
        send(chat_id, "\n".join(lines))
    elif command == "/previous":
        repeat_previous_set(chat_id, user_id, by_id)
    elif command == "/cancel":
        cancel_set(chat_id, user_id)
    elif command == "/stats":
        show_stats(chat_id, user_id)
    else:
        send(chat_id, "Use /next, /batch <number>, /batches, /previous, /stats, or /help.")


def active(conn: sqlite3.Connection, user_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM sessions WHERE user_id=? AND status='active' ORDER BY id DESC LIMIT 1",
        (user_id,),
    ).fetchone()


def choose_set(conn: sqlite3.Connection, user_id: int, questions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    recent = {r["question_id"] for r in conn.execute(
        "SELECT question_id FROM attempts WHERE user_id=? ORDER BY id DESC LIMIT 40", (user_id,)
    ).fetchall()}
    fresh = [q for q in questions if str(q["id"]) not in recent]
    pool = fresh if len(fresh) >= QUIZ_LENGTH else questions
    patterns = [
        {"English": 2, "Arithmetic": 3, "General Studies": 3},
        {"English": 3, "Arithmetic": 2, "General Studies": 3},
        {"English": 2, "Arithmetic": 2, "General Studies": 4},
    ]
    completed = conn.execute(
        "SELECT COUNT(*) AS n FROM sessions WHERE user_id=? AND status='complete'", (user_id,)
    ).fetchone()["n"]
    quotas = patterns[completed % len(patterns)]
    rng = random.SystemRandom()
    chosen: list[dict[str, Any]] = []
    chosen_ids: set[str] = set()
    for section, quota in quotas.items():
        candidates = [q for q in pool if q["section"] == section]
        rng.shuffle(candidates)
        for q in candidates[:quota]:
            chosen.append(q)
            chosen_ids.add(str(q["id"]))
    rest = [q for q in pool if str(q["id"]) not in chosen_ids]
    rng.shuffle(rest)
    for q in rest[: max(0, QUIZ_LENGTH - len(chosen))]:
        chosen.append(q)
        chosen_ids.add(str(q["id"]))
    if len(chosen) < QUIZ_LENGTH:
        rest = [q for q in questions if str(q["id"]) not in chosen_ids]
        rng.shuffle(rest)
        chosen.extend(rest[: QUIZ_LENGTH - len(chosen)])
    rng.shuffle(chosen)
    return chosen[:QUIZ_LENGTH]


def start_set(
    chat_id: int, user_id: int, questions: list[dict[str, Any]],
    by_id: dict[str, dict[str, Any]], batch_no: int = 0,
    selected_override: list[dict[str, Any]] | None = None,
) -> None:
    with db() as conn:
        if active(conn, user_id):
            send(chat_id, "You already have a set in progress. Answer the current question or use /cancel.")
            return
        attempted = {row[0] for row in conn.execute(
            "SELECT DISTINCT question_id FROM attempts WHERE user_id=?", (user_id,)
        ).fetchall()}
        remaining = sum(1 for q in questions if str(q["id"]) not in attempted)
        notify_admin = False
        if selected_override is None:
            bank_version = hashlib.sha256(
                "\n".join(sorted(str(q["id"]) for q in questions)).encode("utf-8")
            ).hexdigest()[:12]
            notice_key = f"low_bank_notice:{user_id}:{bank_version}"
            notify_admin = remaining <= LOW_BANK_THRESHOLD and not conn.execute(
                "SELECT 1 FROM meta WHERE key=?", (notice_key,)
            ).fetchone()
            if notify_admin:
                conn.execute("INSERT INTO meta(key, value) VALUES (?, ?)", (notice_key, utc_now()))
        selected = selected_override if selected_override is not None else choose_set(conn, user_id, questions)
        cur = conn.execute(
            "INSERT INTO sessions(user_id, status, created_at, total, batch_no) VALUES (?, 'active', ?, ?, ?)",
            (user_id, utc_now(), len(selected), batch_no),
        )
        session_id = int(cur.lastrowid)
        for pos, q in enumerate(selected):
            conn.execute(
                "INSERT INTO session_questions(session_id, position, question_id) VALUES (?, ?, ?)",
                (session_id, pos, str(q["id"])),
            )
    batch_label = f"Batch {batch_no}" if batch_no else "Mixed batches"
    send(chat_id, f"Starting {batch_label}: {len(selected)} questions, one at a time.")
    if selected_override is None and remaining <= LOW_BANK_THRESHOLD:
        send(chat_id, f"You have {remaining} questions in this bank that you haven't answered yet. The bot may repeat questions soon.")
    if notify_admin and ADMIN_ID.isdigit():
        try:
            send(int(ADMIN_ID), f"Question bank is running low for learner {user_id}: {remaining} unanswered questions remain. Ask Codex to prepare the next WBPSC Clerkship batch and save it under data/batches/; the bot will load it automatically.")
        except Exception:
            log.exception("Could not send low-bank notice to admin")
    send_question(chat_id, session_id, 0, by_id)


def repeat_previous_set(chat_id: int, user_id: int, by_id: dict[str, dict[str, Any]]) -> None:
    with db() as conn:
        previous = conn.execute(
            "SELECT id, batch_no FROM sessions WHERE user_id=? AND status='complete' ORDER BY id DESC LIMIT 1",
            (user_id,),
        ).fetchone()
        if previous:
            rows = conn.execute(
                "SELECT question_id FROM session_questions WHERE session_id=? ORDER BY position",
                (previous["id"],),
            ).fetchall()
        else:
            rows = []
    if not previous or not rows:
        send(chat_id, "You don't have a completed set to repeat yet. Use /next or /batch <number> first.")
        return
    question_ids = [row["question_id"] for row in rows]
    if any(qid not in by_id for qid in question_ids):
        send(chat_id, "That set's questions are no longer available in the loaded bank.")
        return
    selected = [by_id[qid] for qid in question_ids]
    batch_no = int(previous["batch_no"])
    start_set(chat_id, user_id, selected, by_id, batch_no=batch_no, selected_override=selected)


def send_question(chat_id: int, session_id: int, pos: int, by_id: dict[str, dict[str, Any]]) -> None:
    with db() as conn:
        session = conn.execute("SELECT total, status, batch_no FROM sessions WHERE id=?", (session_id,)).fetchone()
        row = conn.execute(
            "SELECT question_id FROM session_questions WHERE session_id=? AND position=?",
            (session_id, pos),
        ).fetchone()
        session_rows = conn.execute(
            "SELECT question_id FROM session_questions WHERE session_id=? ORDER BY position",
            (session_id,),
        ).fetchall()
    if not session or session["status"] != "active" or not row:
        return
    q = by_id[row["question_id"]]
    batch_label = f"Batch {session['batch_no']}" if session["batch_no"] else "Mixed batches"
    sources = {by_id[item["question_id"]].get("source", "Source not recorded") for item in session_rows}
    if len(sources) == 1:
        source_line = f"Source: {next(iter(sources))}\n" if pos == 0 else ""
    else:
        source_line = f"Source: {q.get('source', 'Source not recorded')}\n"
    text = (f"{batch_label} | {pos + 1}/{session['total']} | {q['section']} - {q['topic']}\n"
            f"{source_line}\n{q['prompt']}")
    keyboard = []
    for letter, option in q["options"].items():
        label = f"{letter}) {option}"
        keyboard.append([{"text": label[:64], "callback_data": f"a:{session_id}:{pos}:{letter}"}])
    send(chat_id, text, {"inline_keyboard": keyboard})


def handle_callback(callback: dict[str, Any], by_id: dict[str, dict[str, Any]]) -> None:
    callback_id = callback["id"]
    user, message, data = callback.get("from", {}), callback.get("message", {}), callback.get("data", "")
    chat = message.get("chat", {})
    if not user or chat.get("type") != "private":
        api("answerCallbackQuery", {"callback_query_id": callback_id, "text": "Use the bot in a private chat."})
        return
    user_id = int(user["id"])
    if not is_allowed(user_id):
        api("answerCallbackQuery", {"callback_query_id": callback_id, "text": "Access is not enabled."})
        return
    try:
        prefix, sid_text, pos_text, letter = data.split(":")
        if prefix != "a":
            raise ValueError()
        session_id, pos = int(sid_text), int(pos_text)
    except ValueError:
        api("answerCallbackQuery", {"callback_query_id": callback_id, "text": "This button is no longer valid."})
        return

    with db() as conn:
        session = conn.execute(
            "SELECT * FROM sessions WHERE id=? AND user_id=?", (session_id, user_id)
        ).fetchone()
        item = conn.execute(
            "SELECT * FROM session_questions WHERE session_id=? AND position=?",
            (session_id, pos),
        ).fetchone()
        if not session or session["status"] != "active" or not item or item["selected"] is not None:
            api("answerCallbackQuery", {"callback_query_id": callback_id, "text": "Already answered or closed."})
            return
        answered = conn.execute(
            "SELECT COUNT(*) FROM session_questions WHERE session_id=? AND selected IS NOT NULL",
            (session_id,),
        ).fetchone()[0]
        if pos != answered:
            api("answerCallbackQuery", {"callback_query_id": callback_id, "text": "Please answer the current question."})
            return
        q = by_id[item["question_id"]]
        if letter not in q["options"]:
            api("answerCallbackQuery", {"callback_query_id": callback_id, "text": "Invalid choice."})
            return
        correct = int(letter == q["answer"])
        conn.execute(
            "UPDATE session_questions SET selected=?, is_correct=? WHERE session_id=? AND position=?",
            (letter, correct, session_id, pos),
        )
        conn.execute("UPDATE sessions SET score=score+? WHERE id=?", (correct, session_id))
        conn.execute(
            "INSERT INTO attempts(user_id, question_id, is_correct, attempted_at) VALUES (?, ?, ?, ?)",
            (user_id, item["question_id"], correct, utc_now()),
        )
        answered += 1
        total, score = int(session["total"]), int(session["score"]) + correct
    api("answerCallbackQuery", {"callback_query_id": callback_id, "text": "Answer recorded."})
    if answered < total:
        send(int(chat["id"]), f"Recorded ({answered}/{total}).")
        send_question(int(chat["id"]), session_id, answered, by_id)
    else:
        finish_set(int(chat["id"]), session_id, by_id, score, total)


def finish_set(chat_id: int, session_id: int, by_id: dict[str, dict[str, Any]], score: int, total: int) -> None:
    with db() as conn:
        conn.execute(
            "UPDATE sessions SET status='complete', finished_at=? WHERE id=?",
            (utc_now(), session_id),
        )
        rows = conn.execute(
            "SELECT position, question_id, selected, is_correct FROM session_questions "
            "WHERE session_id=? ORDER BY position",
            (session_id,),
        ).fetchall()
        session = conn.execute("SELECT batch_no FROM sessions WHERE id=?", (session_id,)).fetchone()
    batch_label = f"Batch {session['batch_no']}" if session and session["batch_no"] else "Mixed batches"
    lines = [f"{batch_label} · set complete: {score}/{total} correct."]
    for row in rows:
        q = by_id[row["question_id"]]
        letter = q["answer"]
        mark = "Correct" if row["is_correct"] else "Not quite"
        lines.append(
            f"{row['position'] + 1}. {mark}. Your answer: {row['selected']}; "
            f"correct: {letter}) {q['options'][letter]}\n{q['explanation']}"
        )
    chunk = ""
    for line in lines:
        if len(chunk) + len(line) + 2 > 3900:
            send(chat_id, chunk)
            chunk = ""
        chunk += ("\n\n" if chunk else "") + line
    if chunk:
        send(chat_id, chunk)


def cancel_set(chat_id: int, user_id: int) -> None:
    with db() as conn:
        session = active(conn, user_id)
        if not session:
            send(chat_id, "You don't have a set in progress.")
            return
        conn.execute(
            "UPDATE sessions SET status='cancelled', finished_at=? WHERE id=?",
            (utc_now(), session["id"]),
        )
    send(chat_id, "Set cancelled. Previously submitted answers remain in your history.")


def show_stats(chat_id: int, user_id: int) -> None:
    with db() as conn:
        totals = conn.execute(
            "SELECT COUNT(*) AS attempts, COALESCE(SUM(is_correct),0) AS correct "
            "FROM attempts WHERE user_id=?", (user_id,)
        ).fetchone()
        rounds = conn.execute(
            "SELECT COUNT(*) AS n FROM sessions WHERE user_id=? AND status='complete'", (user_id,)
        ).fetchone()["n"]
    accuracy = 100 * totals["correct"] / totals["attempts"] if totals["attempts"] else 0
    send(chat_id, f"Completed sets: {rounds}\nQuestions answered: {totals['attempts']}\n"
         f"Correct: {totals['correct']}\nAccuracy: {accuracy:.1f}%")


def handle_update(
    update: dict[str, Any], questions: list[dict[str, Any]],
    by_id: dict[str, dict[str, Any]], batches: dict[int, dict[str, Any]],
) -> None:
    if "message" in update:
        handle_message(update["message"], questions, by_id, batches)
    elif "callback_query" in update:
        handle_callback(update["callback_query"], by_id)


def main() -> None:
    if not TOKEN:
        raise SystemExit("Set TELEGRAM_BOT_TOKEN in the local .env file first.")
    if not BANK_PATH.exists():
        raise SystemExit(f"Question bank not found: {BANK_PATH}")
    questions, by_id, batches = load_bank(BANK_PATH)
    init_db()
    log.info("Loaded %d questions in %d numbered batches. Starting Telegram long polling.", len(questions), len(batches))
    offset = offset_get()
    while True:
        try:
            payload: dict[str, Any] = {
                "timeout": POLL_SECONDS,
                "allowed_updates": ["message", "callback_query"],
            }
            if offset is not None:
                payload["offset"] = offset
            updates = api("getUpdates", payload) or []
            for update in updates:
                try:
                    previous_count = len(questions)
                    try:
                        questions, by_id, batches = load_bank(BANK_PATH)
                    except Exception:
                        log.exception("Could not reload the question bank; keeping the last valid version.")
                    if len(questions) != previous_count:
                        log.info("Reloaded question bank: %d questions available.", len(questions))
                    handle_update(update, questions, by_id, batches)
                except Exception:
                    log.exception("Could not process update %s", update.get("update_id"))
                offset = int(update["update_id"]) + 1
                offset_set(offset)
        except KeyboardInterrupt:
            log.info("Bot stopped.")
            return
        except Exception:
            log.exception("Polling failed; retrying in five seconds.")
            time.sleep(5)


if __name__ == "__main__":
    main()
