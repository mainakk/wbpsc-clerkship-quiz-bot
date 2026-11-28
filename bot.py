# Compatibility entry point for users who still launch the old script directly.
# Preferred: install the project in editable mode and run `python -m clerkship_bot`.
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from clerkship_bot.app import main  # noqa: E402

if __name__ == "__main__":
    main()
