"""Load append-only question packs and divide the corpus into quiz batches."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)


@dataclass
class QuestionCatalog:
    questions: list[dict[str, Any]]
    by_id: dict[str, dict[str, Any]]
    batches: dict[int, list[dict[str, Any]]]
    pending_count: int


def _validate_questions(records: Any, source: Path) -> list[dict[str, Any]]:
    if not isinstance(records, list) or not records:
        raise ValueError(f"No questions found in {source}")
    required = ("id", "section", "topic", "prompt", "options", "answer", "explanation")
    checked: list[dict[str, Any]] = []
    seen: set[str] = set()
    for question in records:
        if not isinstance(question, dict) or any(field not in question for field in required):
            raise ValueError(f"Invalid question record in {source}: {question!r}")
        question_id = str(question["id"])
        options = question["options"]
        if (not question_id or question_id in seen or not isinstance(options, dict)
                or question["answer"] not in options):
            raise ValueError(f"Invalid or duplicate question ID/options in {source}: {question_id}")
        seen.add(question_id)
        checked.append(question)
    return checked


def make_practice_batches(questions: list[dict[str, Any]], quiz_length: int = 5) -> dict[int, list[dict[str, Any]]]:
    if quiz_length < 1:
        raise ValueError("quiz_length must be positive")
    batch_count = len(questions) // quiz_length
    return {
        number: questions[(number - 1) * quiz_length:number * quiz_length]
        for number in range(1, batch_count + 1)
    }


def next_practice_batch_number(last_batch: int, batches: dict[int, list[dict[str, Any]]]) -> int | None:
    if not batches:
        return None
    candidate = last_batch + 1
    return candidate if candidate in batches else min(batches)


def load_question_bank(
    starter_path: Path,
    pack_dir: Path,
    quiz_length: int = 5,
) -> QuestionCatalog:
    starter_data = json.loads(starter_path.read_text(encoding="utf-8"))
    if not isinstance(starter_data, dict):
        raise ValueError(f"Question bank must be an object: {starter_path}")
    questions = _validate_questions(starter_data.get("questions"), starter_path)
    by_id = {str(question["id"]): question for question in questions}
    pack_numbers: set[int] = set()

    def pack_sort_key(pack_path: Path) -> tuple[int, str]:
        match = re.fullmatch(r"pack_(\d+)", pack_path.stem, flags=re.IGNORECASE)
        return (int(match.group(1)), pack_path.name.lower()) if match else (2**63, pack_path.name.lower())

    for pack_path in sorted(pack_dir.glob("pack_*.json"), key=pack_sort_key):
        try:
            match = re.fullmatch(r"pack_(\d+)", pack_path.stem, flags=re.IGNORECASE)
            if not match:
                raise ValueError("filename must use the format pack_NNN.json")
            pack_number = int(match.group(1))
            if pack_number < 2 or pack_number in pack_numbers:
                raise ValueError(f"question-pack number {pack_number} is reserved or duplicated")
            pack_data = json.loads(pack_path.read_text(encoding="utf-8"))
            if not isinstance(pack_data, dict):
                raise ValueError("question pack must be a JSON object")
            pack_questions = _validate_questions(pack_data.get("questions"), pack_path)
            pack_ids = {str(question["id"]) for question in pack_questions}
            if pack_ids.intersection(by_id):
                raise ValueError("question IDs already exist in an earlier pack")
            questions.extend(pack_questions)
            by_id.update({str(question["id"]): question for question in pack_questions})
            pack_numbers.add(pack_number)
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            log.warning("Ignoring question pack %s: %s", pack_path.name, exc)

    batches = make_practice_batches(questions, quiz_length)
    return QuestionCatalog(questions, by_id, batches, len(questions) % quiz_length)
