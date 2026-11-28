# WBPSC Clerkship Telegram Quiz Bot

A local Telegram bot for WBPSC Clerkship Part-I practice. It delivers configurable quizzes (five questions by default), preloads each batch with answer buttons, grades answers, explains results, and keeps a separate history for each Telegram user. Runtime code uses Python's standard library and SQLite; quiz delivery does not call an AI API.

## Features

- `QUIZ_LENGTH` questions per numbered practice batch, defaulting to five. All questions and answer buttons are preloaded when the batch starts; selections are drafts until **Submit batch**, so learners can change them and correctness is not revealed early.
- `/next` moves forward one practice batch and is the only command that unlocks a new one; after submission, the result offers Yes/No buttons to start the next batch without typing `/next`; `/previous` steps back; `/goto N` revisits unlocked history; `/history` shows generated and unlocked ranges.
- Each prompt identifies its practice-batch number and source PDF. A shared PDF is shown once per set; mixed sources are labeled per question.
- Answers, score, and explanations appear after the batch.
- New question packs are loaded live when Telegram updates arrive.
- Learners require owner approval; their histories are separate.
- Processing errors are logged with a traceback to the rotating local diagnostic log. The console is limited to warnings and errors; learners get a safe reference number and the owner receives a Telegram alert telling them where to find the log.
- A lock beside the SQLite database prevents two bot processes from polling Telegram at the same time.
- Active quiz sessions are stored in SQLite. After a restart, the bot resends each interrupted batch and the learner continues from the next unanswered question; the database is not replaced or reset.

## Question packs vs. practice batches

A **question pack** is a JSON corpus file. The starter corpus is `data/question_bank.json`; add future corpora as `data/question_packs/pack_002.json`, `pack_003.json`, and so on. Pack numbering identifies files only.

A **practice batch** is one learner quiz containing `QUIZ_LENGTH` questions. The bot combines the starter corpus and additional packs in order, then groups the questions into numbered sets of that size. These batch numbers are independent of pack numbers. With the default of five, 50 questions make ten complete batches and `/history` shows `[1, 10]`. Set `QUIZ_LENGTH=4` or `QUIZ_LENGTH=1` when smaller batches are more readable; set it to 8 to retain the earlier grouping. Append packs; do not edit or reorder existing packs after learners start, so earlier practice-batch numbers stay stable.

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

If the bot hits an error while handling a learner action, the traceback is written to `logs/clerkship_bot.log` (with a few rotated backups). The terminal shows warnings and errors only. The learner receives a message asking them to contact the owner and share a reference number; the owner gets that reference and the error type in Telegram. Use the reference and update ID to locate the matching `Could not process update ...` traceback in the diagnostic log. Set `LOG_LEVEL=DEBUG` in the private `.env` when a detailed timing investigation is needed; keep `CONSOLE_LOG_LEVEL=WARNING` to avoid flooding the terminal. If the laptop loses internet or Telegram itself is unreachable, the bot cannot send a Telegram notice; it logs the polling failure and retries.

## Telegram commands

- `/next` moves the checkpoint forward one batch. It unlocks Batch 1 at the start, then opens a new future batch only one step at a time. When the learner is behind their unlocked history, it moves forward within that history first.
- `/history` reports the generated range, such as `[1, 6]`, the learner's unlocked history, and any pending questions.
- `/goto 3` revisits Batch 3 only if the learner has already unlocked it. To open a future batch, use `/next` one step at a time.
- `/previous` moves back one batch within the learner's unlocked history. Use `/goto N` to revisit a particular unlocked batch.
- `/cancel` cancels an open batch.
- `/stats` shows practice totals.
- `/myid` shows the Telegram user ID.
- `/allow 123456789` approves a learner; only the owner can use this command.

A learner opens the bot, sends `/myid`, and shares the number with the owner. The owner approves them by sending `/allow <their-ID>` to the bot from the owner's Telegram account.

## Add a question pack

When a learner's unanswered corpus reaches 16 or fewer questions, the bot warns them and messages the owner. In Codex, run the `wbpsc-question-batches` skill and ask for a question pack size (default 50; can be about 50–500). The skill saves a new `pack_NNN.json` in `data/question_packs/`, with globally unique question IDs, checked answers, explanations, and PDF source filenames.

The running bot loads a saved valid pack on the next Telegram update without restart. `/history` then reports the expanded practice-batch range. If the pack was only committed remotely, sync it to this laptop's project folder first. See [the question-pack workflow](docs/GENERATE_QUESTION_BATCH.md).

### Batch size and preload behavior

Set `QUIZ_LENGTH` in `.env` to control both the practice-batch size and the number of questions preloaded when a batch starts. The default is `5`; use `4` for shorter screens, `8` for the earlier batch size, or `1` to approximate the original one-question-at-a-time experience. Telegram still delivers answer callbacks over the network, but the bot does not send a new question after each answer.

## Project structure

- `src/clerkship_bot/`: configuration, question-pack loading, storage, Telegram API, quiz rules, and application runner.
- `tests/`: unit tests for pack loading, fixed-size batch numbering, and database migration.
- `.agents/skills/wbpsc-question-batches/`: reusable skill that builds new packs.
- `data/question_bank.json`: starter question corpus.
- `data/question_packs/`: appended question corpus files.

Project instructions and durable decisions are in [AGENTS.md](AGENTS.md).
Owner commands and admin responsibilities are in the [admin guide](docs/ADMIN_GUIDE.md).
The repeatable staging and Telegram Desktop smoke-test procedure is in the [Telegram E2E runbook](docs/TELEGRAM_E2E.md).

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
