"""Environment and filesystem configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class Settings:
    token: str
    admin_id: str
    bank_path: Path
    pack_dir: Path
    db_path: Path
    poll_seconds: int = 25
    quiz_length: int = 5
    low_bank_threshold: int = 16
    log_level: str = "INFO"
    console_log_level: str = "WARNING"
    log_file: Path = PROJECT_ROOT / "logs" / "clerkship_bot.log"

    @classmethod
    def from_environment(cls, root: Path = PROJECT_ROOT) -> "Settings":
        env_path = Path(os.getenv("BOT_ENV_FILE", str(root / ".env")))
        load_dotenv(env_path)
        return cls(
            token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
            admin_id=os.getenv("ADMIN_TELEGRAM_ID", "").strip(),
            bank_path=Path(os.getenv("QUESTION_BANK_PATH", str(root / "data" / "question_bank.json"))),
            pack_dir=Path(os.getenv("QUESTION_PACK_DIR", str(root / "data" / "question_packs"))),
            db_path=Path(os.getenv("BOT_DB_PATH", str(root / "data" / "bot_state.sqlite3"))),
            poll_seconds=int(os.getenv("POLL_SECONDS", "25")),
            quiz_length=int(os.getenv("QUIZ_LENGTH", "5")),
            low_bank_threshold=int(os.getenv("LOW_BANK_THRESHOLD", "16")),
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
            console_log_level=os.getenv("CONSOLE_LOG_LEVEL", "WARNING").upper(),
            log_file=Path(os.getenv("LOG_FILE", str(root / "logs" / "clerkship_bot.log"))),
        )
