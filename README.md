# WBPSC Clerkship Telegram Quiz Bot

A local Telegram bot for WBPSC Clerkship Part-I practice. It delivers eight-question quizzes, grades answers, explains results, and keeps a separate history for each Telegram user. Runtime code uses Python's standard library and SQLite; quiz delivery does not call an AI API.

## Features

- Eight questions per numbered practice batch, served one at a time with Telegram answer buttons.
- `/next` moves to the learner's next practice batch; `/batch N` jumps to a chosen batch; `/previous` repeats the last completed batch; `/batches` shows the available range.
- Each prompt identifies its practice-batch number and source PDF. A shared PDF is shown once per set; mixed sources are labeled per question.
- Answers, score, and explanations appear after the batch.
- New question packs are loaded live when Telegram updates arrive.
- Learners require owner approval; their histories are separate.
- Processing errors are logged with a traceback to the running console. Learners get a safe reference number; the owner receives a Telegram alert telling them where to find the log.

## Question packs vs. practice batches

A **question pack** is a JSON corpus file. The starter corpus is `data/question_bank.json`; add future corpora as `data/question_packs/pack_002.json`, `pack_003.json`, and so on. Pack numbering identifies files only.

A **practice batch** is one learner quiz of eight questions. The bot combines the starter corpus and additional packs in order, then groups the questions into numbered sets of eight. These batch numbers are independent of pack numbers. For 50 questions, `/batches` shows `[1, 6]` and reports two pending questions. When six more questions arrive, those two and the six new ones form practice Batch 7. This keeps all questions available without making short quizzes. Append packs; do not edit or reorder existing packs after learners start, so earlier practice-batch numbers stay stable.

## Setup

Requires Python 3.11+, a Telegram bot token from @BotFather, and an internet connection while running.

From the project folder in PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\python -m pip install -e .
Copy-Item .env.example .env
notepad .env
.\.venv\Scripts\python -m clerkship_bot
```

Set `TELEGRAM_BOT_TOKEN` in `.env`. On the first run, send `/myid` to the Telegram bot, put your numeric ID in `ADMIN_TELEGRAM_ID`, stop the process with Ctrl+C, and start it again. Keep `.env` private; Git ignores it. For development, use `python -m pip install -e ".[dev]"` to include the optional skill-file validator dependency.

The bot uses Telegram long polling; no public port or webhook is needed. It is unavailable while the laptop is asleep, offline, or the process is stopped.

## Errors while practicing

If the bot hits an error while handling a learner action, the traceback appears in the VS Code terminal running the bot. The learner receives a message asking them to contact the owner and share a reference number; the owner gets that reference and the error type in Telegram. Use the reference to locate the matching `Could not process update ...` traceback in the console. If the laptop loses internet or Telegram itself is unreachable, the bot cannot send a Telegram notice; it logs the polling failure in the console and retries.

## Telegram commands

- `/next` starts the next practice batch for that learner. After the last batch, it wraps to Batch 1.
- `/batches` reports a range such as `[1, 6]` and any pending questions.
- `/batch 3` starts practice Batch 3.
- `/previous` repeats the exact questions from that learner's last completed batch.
- `/cancel` cancels an open batch.
- `/stats` shows practice totals.
- `/myid` shows the Telegram user ID.
- `/allow 123456789` approves a learner; only the owner can use this command.

A learner opens the bot, sends `/myid`, and shares the number with the owner. The owner approves them by sending `/allow <their-ID>` to the bot from the owner's Telegram account.

## Add a question pack

When a learner's unanswered corpus reaches 16 or fewer questions, the bot warns them and messages the owner. In Codex, run the `wbpsc-question-batches` skill and ask for a question pack size (default 50; can be about 50–500). The skill saves a new `pack_NNN.json` in `data/question_packs/`, with globally unique question IDs, checked answers, explanations, and PDF source filenames.

The running bot loads a saved valid pack on the next Telegram update without restart. `/batches` then reports the expanded practice-batch range. If the pack was only committed remotely, sync it to this laptop's project folder first. See [the question-pack workflow](docs/GENERATE_QUESTION_BATCH.md).

## Project structure

- `src/clerkship_bot/`: configuration, question-pack loading, storage, Telegram API, quiz rules, and application runner.
- `tests/`: unit tests for pack loading, fixed-size batch numbering, and database migration.
- `.agents/skills/wbpsc-question-batches/`: reusable skill that builds new packs.
- `data/question_bank.json`: starter question corpus.
- `data/question_packs/`: appended question corpus files.

Project instructions and durable decisions are in [AGENTS.md](AGENTS.md).

## Development

Install development tools and run the unit suite:

```powershell
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m unittest discover -s tests -v
```

`requirements-dev.txt` is also available for installing PyYAML (skill-file validation) into a virtual environment. The unit tests use Python's built-in `unittest` and need no test framework dependency.

## Local data and privacy

- `.env` contains the Telegram token and owner ID; never commit it.
- `data/bot_state.sqlite3` contains Telegram IDs, approvals, sessions, and answers; it is ignored by Git.
- Original exam PDFs remain in the local Telegram materials folder and are not copied into this repository.
- Keep the repository private because question packs include answer keys.
