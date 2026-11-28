"""SQLite persistence for users, quiz sessions, and learner progress."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=20)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self, admin_id: str = "") -> None:
        with self.connect() as conn:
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
                    batch_no INTEGER NOT NULL DEFAULT 0,
                    next_prompt TEXT NOT NULL DEFAULT 'none'
                );
                CREATE TABLE IF NOT EXISTS session_questions(
                    session_id INTEGER NOT NULL, position INTEGER NOT NULL, question_id TEXT NOT NULL,
                    selected TEXT, is_correct INTEGER, PRIMARY KEY(session_id, position)
                );
                CREATE TABLE IF NOT EXISTS attempts(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
                    question_id TEXT NOT NULL, is_correct INTEGER NOT NULL, attempted_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS learner_progress(
                    user_id INTEGER PRIMARY KEY, current_batch INTEGER NOT NULL DEFAULT 0,
                    highest_unlocked_batch INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS admin_actions(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, actor_user_id INTEGER NOT NULL,
                    target_user_id INTEGER NOT NULL, command TEXT NOT NULL,
                    batch_no INTEGER, outcome TEXT NOT NULL, created_at TEXT NOT NULL
                );
                """
            )
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(sessions)")}
            if "batch_no" not in columns:
                conn.execute("ALTER TABLE sessions ADD COLUMN batch_no INTEGER NOT NULL DEFAULT 0")
            if "next_prompt" not in columns:
                conn.execute("ALTER TABLE sessions ADD COLUMN next_prompt TEXT NOT NULL DEFAULT 'none'")
            question_columns = {row["name"] for row in conn.execute("PRAGMA table_info(session_questions)")}
            if "draft" not in question_columns:
                conn.execute("ALTER TABLE session_questions ADD COLUMN draft TEXT")
            conn.execute(
                "UPDATE session_questions SET draft=selected "
                "WHERE draft IS NULL AND selected IS NOT NULL"
            )
            conn.execute(
                "UPDATE session_questions SET selected=NULL, is_correct=NULL "
                "WHERE selected IS NOT NULL AND session_id IN "
                "(SELECT id FROM sessions WHERE status='active')"
            )
            conn.execute("UPDATE sessions SET score=0 WHERE status='active'")
            numbering = conn.execute(
                "SELECT value FROM meta WHERE key='practice_batch_numbering'"
            ).fetchone()
            if not numbering:
                # Previous versions stored source-file numbers here; reset labels once.
                conn.execute("UPDATE sessions SET batch_no=0")
                conn.execute("INSERT INTO meta(key, value) VALUES ('practice_batch_numbering', '1')")
            if admin_id.isdigit():
                conn.execute(
                    """INSERT INTO users(user_id, allowed, joined_at) VALUES (?, 1, ?)
                       ON CONFLICT(user_id) DO UPDATE SET allowed=1""",
                    (int(admin_id), utc_now()),
                )

    def offset_get(self) -> int | None:
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM meta WHERE key='update_offset'").fetchone()
        return int(row["value"]) if row else None

    def offset_set(self, value: int) -> None:
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO meta(key, value) VALUES ('update_offset', ?)
                   ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
                (str(value),),
            )

    def ensure_user(self, user: dict) -> None:
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO users(user_id, first_name, username, allowed, joined_at)
                   VALUES (?, ?, ?, 0, ?)
                   ON CONFLICT(user_id) DO UPDATE SET
                   first_name=excluded.first_name, username=excluded.username""",
                (int(user["id"]), user.get("first_name", ""), user.get("username", ""), utc_now()),
            )

    def is_allowed(self, user_id: int, admin_id: str) -> bool:
        if admin_id.isdigit() and user_id == int(admin_id):
            return True
        with self.connect() as conn:
            row = conn.execute("SELECT allowed FROM users WHERE user_id=?", (user_id,)).fetchone()
        return bool(row and row["allowed"])

    def approve(self, user_id: int) -> None:
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO users(user_id, allowed, joined_at) VALUES (?, 1, ?)
                   ON CONFLICT(user_id) DO UPDATE SET allowed=1""",
                (user_id, utc_now()),
            )

    def has_active_session(self, user_id: int) -> bool:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM sessions WHERE user_id=? AND status='active' ORDER BY id DESC LIMIT 1",
                (user_id,),
            ).fetchone()
        return row is not None

    def active_sessions(self) -> list[tuple[int, int, int, int]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT id, user_id, batch_no, total FROM sessions "
                "WHERE status='active' ORDER BY id"
            ).fetchall()
        return [(int(row["id"]), int(row["user_id"]), int(row["batch_no"]), int(row["total"])) for row in rows]

    def create_session(self, user_id: int, question_ids: list[str], batch_no: int) -> int | None:
        with self.connect() as conn:
            active = conn.execute(
                "SELECT 1 FROM sessions WHERE user_id=? AND status='active' LIMIT 1", (user_id,)
            ).fetchone()
            if active:
                return None
            cursor = conn.execute(
                "INSERT INTO sessions(user_id, status, created_at, total, batch_no) VALUES (?, 'active', ?, ?, ?)",
                (user_id, utc_now(), len(question_ids), batch_no),
            )
            session_id = int(cursor.lastrowid)
            conn.executemany(
                "INSERT INTO session_questions(session_id, position, question_id) VALUES (?, ?, ?)",
                [(session_id, position, question_id) for position, question_id in enumerate(question_ids)],
            )
        return session_id
