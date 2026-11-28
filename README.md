# WBPSC Clerkship Telegram Quiz Bot

A local Telegram bot that serves a prebuilt WBPSC Clerkship Part-I bank, grades answers, explains results, and stores independent practice history for each Telegram user. It uses Python's standard library and SQLite. Quiz sessions do not call an AI API.

## What it does

- Gives eight questions one at a time, either mixed across batches or from a numbered batch.
- Supports `/previous` to repeat the last completed set, `/batch N` to practice a numbered batch, and `/batches` to list available batches.
- Uses Telegram inline buttons for answers.
- Shows a shared source PDF once per set, or the source PDF with each question when a set uses multiple files.
- Shows score, correct answers, and explanations after the set.
- Reduces repeats based on the learner's recent attempts.
- Keeps each Telegram user's history separate.
- Restricts practice to users approved by the bot owner.
- Warns the learner and messages the owner once when that learner has 16 or fewer unanswered questions left in the current bank.
- Picks up new valid JSON batches in `data/batches` while running, without a restart.

## Requirements

- Windows laptop with Python 3.11 or newer.
- Internet connection while the bot runs.
- A Telegram bot token created with @BotFather.
- The local bank at data/question_bank.json.

## Create and configure the Telegram bot

1. In Telegram, open @BotFather, send /newbot, and follow its instructions.
2. Copy .env.example to .env.
3. Add the token to TELEGRAM_BOT_TOKEN. Keep .env private; Git ignores it.
4. Run python bot.py.
5. Send /myid from your own Telegram account. Add the numeric ID as ADMIN_TELEGRAM_ID in .env, then restart the bot.
6. Your wife opens the bot and sends `/myid`. She shares the number it returns with you. From your own Telegram account, send the bot `/allow <her-ID>` to approve her.

## Quiz commands

- `/next` starts an 8-question mixed set from the entire bank.
- `/batches` lists the numbered banks and their question counts. Batch 1 is the starter bank; added files such as `data/batches/batch_002.json` become Batch 2.
- `/batch 2` starts a new 8-question set drawn only from Batch 2.
- `/previous` repeats the exact questions from your last completed 8-question set. It does not change the meaning of `/next`.

## Admin checklist

- Keep the bot running on your laptop while either of you practices.
- To approve a learner: have them open the bot, press **Start**, and send `/myid`; then send `/allow <their-ID>` to the bot from your own Telegram account. They can then send `/next` to practice.
- To add questions: when the bot messages you that a learner's bank is running low, run the `wbpsc-question-batches` skill from Codex. Save the generated batch in `data/batches/`; the running bot loads it on the next Telegram update. See [the batch workflow](docs/GENERATE_QUESTION_BATCH.md).
- If you restart the bot or change its `.env` settings, start it again with `python bot.py` from the repository folder.

Never paste the bot token into chat or commit it to GitHub. If exposed, revoke it through @BotFather.

## Run

From this folder in PowerShell:

    Copy-Item .env.example .env
    notepad .env
    python bot.py

Keep the bot process running. It uses Telegram long polling, so it needs no public port or webhook. It is unavailable while the laptop is asleep, offline, or the process is stopped.

## Development tools

The bot itself uses only the Python standard library. Optional skill-validation tools are listed in `requirements-dev.txt`; install them in a virtual environment with `python -m pip install -r requirements-dev.txt`.

## Local files and privacy

- data/question_bank.json contains questions, answer key, explanations, and source filenames.
- data/bot_state.sqlite3 stores Telegram IDs, approvals, quiz sessions, and attempts. Git ignores it.
- .env stores the bot token and local settings. Git ignores it.
- The original PDF collection is not copied into this application.

## Updating questions

The bot reads its starter bank from `data/question_bank.json` and automatically discovers extra batches in `data/batches/*.json`. It checks for updates as Telegram messages arrive, so new batches become available while it is running. Each batch must contain a top-level `questions` array in the same format as the starter bank, and every question must have a unique ID. Invalid files and duplicate IDs are ignored and noted in the bot log.

When a learner has 16 or fewer unanswered questions left, the bot warns them and messages the owner to request a new batch. Ask Codex in this chat to prepare the next batch from the Telegram materials and add it as a new JSON file in `data/batches`. If the bot and Codex are using this same local project folder, it will pick up the saved file automatically. If the file is committed remotely instead, first sync it to this laptop (for example, with `git pull`); the running bot will then load it on the next Telegram update. New questions must use IDs not already present in the bank. Automatic AI drafting inside the bot requires an API key with separate usage billing; ordinary quiz delivery does not.

For the saved step-by-step procedure, see [Generate the next question batch](docs/GENERATE_QUESTION_BATCH.md).

## GitHub

Keep the source as a standalone repository. Do not commit the original PDFs, .env, or SQLite progress database. A private repository is recommended because the question bank includes its answer key.
