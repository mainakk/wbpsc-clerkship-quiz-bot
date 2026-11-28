import json
import logging
import tempfile
import unittest
from pathlib import Path

from clerkship_bot.question_bank import (
    load_question_bank,
    make_practice_batches,
    next_practice_batch_number,
)


def question(number: int) -> dict:
    return {
        "id": f"Q{number:03}",
        "section": "English",
        "topic": "vocabulary",
        "prompt": f"Question {number}?",
        "options": {"A": "one", "B": "two", "C": "three", "D": "four"},
        "answer": "A",
        "explanation": "The correct choice is A.",
        "source": "sample.pdf",
    }


def write_bank(path: Path, questions: list[dict]) -> None:
    path.write_text(json.dumps({"title": "Test", "questions": questions}), encoding="utf-8")


class QuestionBankTests(unittest.TestCase):
    def test_fifty_questions_make_six_full_batches_and_two_pending(self) -> None:
        questions = [question(number) for number in range(1, 51)]
        batches = make_practice_batches(questions, quiz_length=8)
        self.assertEqual(list(batches), [1, 2, 3, 4, 5, 6])
        self.assertTrue(all(len(batch) == 8 for batch in batches.values()))
        self.assertEqual(len(questions) % 8, 2)
        self.assertEqual(batches[6][-1]["id"], "Q048")

    def test_prepared_starter_batches_cover_all_three_exam_sections(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temp:
            pack_dir = Path(temp) / "question_packs"
            pack_dir.mkdir()
            catalog = load_question_bank(
                project_root / "data" / "question_bank.json",
                pack_dir,
                quiz_length=5,
            )
            expected_sections = {"English", "Arithmetic", "General Studies"}
            self.assertEqual(len(catalog.batches), 10)
            self.assertEqual({question["section"] for question in catalog.questions}, expected_sections)
            self.assertTrue(all(len(batch) == 5 for batch in catalog.batches.values()))

    def test_new_pack_completes_pending_questions_without_renumbering_old_batches(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            starter = root / "question_bank.json"
            pack_dir = root / "question_packs"
            pack_dir.mkdir()
            write_bank(starter, [question(number) for number in range(1, 51)])
            write_bank(pack_dir / "pack_002.json", [question(number) for number in range(51, 57)])
            catalog = load_question_bank(starter, pack_dir, quiz_length=8)
            self.assertEqual(len(catalog.batches), 7)
            self.assertEqual(catalog.pending_count, 0)
            self.assertEqual(catalog.batches[6][-1]["id"], "Q048")
            self.assertEqual(
                [item["id"] for item in catalog.batches[7]],
                [f"Q{number:03}" for number in range(49, 57)],
            )

    def test_question_packs_load_in_numeric_order_and_skip_duplicate_ids(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            starter = root / "question_bank.json"
            pack_dir = root / "question_packs"
            pack_dir.mkdir()
            write_bank(starter, [question(1)])
            write_bank(pack_dir / "pack_010.json", [question(10)])
            write_bank(pack_dir / "pack_002.json", [question(2)])
            write_bank(pack_dir / "pack_003.json", [question(2)])
            with self.assertLogs("clerkship_bot.question_bank", level="WARNING") as captured:
                catalog = load_question_bank(starter, pack_dir, quiz_length=1)
            self.assertEqual([item["id"] for item in catalog.questions], ["Q001", "Q002", "Q010"])
            self.assertIn("question IDs already exist", " ".join(captured.output))

    def test_next_batch_advances_and_wraps(self) -> None:
        batches = {1: [], 2: [], 3: []}
        self.assertEqual(next_practice_batch_number(0, batches), 1)
        self.assertEqual(next_practice_batch_number(1, batches), 2)
        self.assertEqual(next_practice_batch_number(3, batches), 1)
        self.assertIsNone(next_practice_batch_number(0, {}))


if __name__ == "__main__":
    unittest.main()
