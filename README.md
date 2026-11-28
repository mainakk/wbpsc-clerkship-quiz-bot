# WBPSC Clerkship Telegram Quiz Bot

A local Telegram bot that serves a prebuilt WBPSC Clerkship Part-I bank, grades answers, explains results, and stores independent practice history for each Telegram user. It uses Python's standard library and SQLite. Quiz sessions do not call an AI API.

## What it does

- Gives eight mixed questions one at a time.
- Uses Telegram inline buttons for answers.
- Shows score, correct answers, and explanations after the set.
- Reduces repeats based on the learner's recent attempts.
- Keeps each Telegram user's history separate.
- Restricts practice to users approved by the bot owner.
- Warns the learner and messages the owner once when that learner has 16 or fewer unanswered questions left in the current bank.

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
6. Your wife opens the bot and sends /myid. You approve her using /allow followed by her ID.

Never paste the bot token into chat or commit it to GitHub. If exposed, revoke it through @BotFather.

## Run

From this folder in PowerShell:

    Copy-Item .env.example .env
    notepad .env
    python bot.py

Keep the bot process running. It uses Telegram long polling, so it needs no public port or webhook. It is unavailable while the laptop is asleep, offline, or the process is stopped.

## Local files and privacy

- data/question_bank.json contains questions, answer key, explanations, and source filenames.
- data/bot_state.sqlite3 stores Telegram IDs, approvals, quiz sessions, and attempts. Git ignores it.
- .env stores the bot token and local settings. Git ignores it.
- The original PDF collection is not copied into this application.

## Updating questions

This first version serves the prepared bank. It does not ingest new PDFs yet. When a learner has 16 or fewer unanswered questions left, the bot warns them and messages the owner to request a new batch. You can then ask Codex in this chat to prepare the next batch from the Telegram materials, review it, and update `data/question_bank.json`. After the updated bank reaches this laptop (for example, by syncing the repo), restart the bot to load it. Automatic AI drafting inside the bot requires an API key with separate usage billing; ordinary quiz delivery does not.

## GitHub

Keep the source as a standalone repository. Do not commit the original PDFs, .env, or SQLite progress database. A private repository is recommended because the question bank includes its answer key.
