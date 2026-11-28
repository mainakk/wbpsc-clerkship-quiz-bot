import tempfile
import unittest
from pathlib import Path

from clerkship_bot.process_lock import SingleInstanceLock


class ProcessLockTests(unittest.TestCase):
    def test_only_one_lock_can_be_held_for_a_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "bot.lock"
            first = SingleInstanceLock(path)
            second = SingleInstanceLock(path)
            with first:
                with self.assertRaises(RuntimeError):
                    second.acquire()
            second.acquire()
            second.release()


if __name__ == "__main__":
    unittest.main()
