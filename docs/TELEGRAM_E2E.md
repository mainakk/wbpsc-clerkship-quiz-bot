# Telegram E2E and latency testing

This runbook describes a repeatable test of the real Telegram path without touching production learner progress.

## Safety boundary

Use a separate Telegram bot created through BotFather, a separate test Telegram account, and a separate SQLite database. Never point a staging process at `.env`, `data/bot_state.sqlite3`, or the production bot token.

Create an untracked `.env.staging` file in the repository root:

```dotenv
TELEGRAM_BOT_TOKEN=<staging bot token>
ADMIN_TELEGRAM_ID=<staging owner Telegram ID>
BOT_DB_PATH=data/staging/bot_state.sqlite3
QUESTION_BANK_PATH=data/question_bank.json
QUESTION_PACK_DIR=data/question_packs
POLL_SECONDS=5
QUIZ_LENGTH=5
LOG_LEVEL=INFO
CONSOLE_LOG_LEVEL=WARNING
LOG_FILE=logs/staging-clerkship_bot.log
```

The `.env.*` ignore rule keeps this file out of Git. Do not paste its values into an issue, test report, or chat.

## Start a staging bot

From the repository root in PowerShell:

```powershell
$env:BOT_ENV_FILE = (Resolve-Path .env.staging)
& .\.venv\Scripts\python.exe -m clerkship_bot
```

`BOT_ENV_FILE` makes the normal application load the staging configuration. The process lock is created beside the staging database, so it cannot collide with the production instance unless both configurations point to the same database.

## Repeatable Telegram Desktop smoke test

Run this with Telegram Desktop signed into the separate test account and open to the staging bot chat:

1. Send `/start`, then `/myid`; verify the account is approved by the staging owner.
2. Send `/history`; record the displayed batch range and learner checkpoint.
3. Send `/next`; verify the configured number of question messages is preloaded.
4. Click one answer and record the time from click until the selection mark appears.
5. Change that answer, choose the remaining answers, and press **Submit batch**.
6. Verify that the result message contains the score and explanations only after submission.
7. Repeat `/history`, `/previous`, and `/goto N` for an unlocked batch.
8. Stop and restart the staging process while a batch is active; verify the batch is resent and the drafts remain available.

Do not run this checklist in the production bot chat unless the owner explicitly accepts that it will create or advance real learner progress.

## Reading the timing evidence

The diagnostic log emits safe records such as:

```text
telegram_api method=answerCallbackQuery outcome=ok duration_ms=...
telegram_api method=editMessageReplyMarkup outcome=ok duration_ms=...
telegram_update update_id=... outcome=processed duration_ms=...
```

The terminal shows warnings and errors only. Set `LOG_LEVEL=DEBUG` in the staging env file when measuring detailed callback timing; never paste the log or staging env file into an issue.

Interpretation:

- A long `getUpdates` duration while no update arrives is normal long polling, not learner-facing lag. Successful idle polls are logged at DEBUG to keep the normal INFO console concise.
- A long `answerCallbackQuery` duration points to Telegram/network delay before the client stops showing its callback progress state.
- A long `editMessageReplyMarkup` duration points to Telegram/network delay while the selected mark is updated.
- A short API duration but long `telegram_update` duration points to local database/service work.
- A stale or expired callback query is recorded as `outcome=stale_callback` without a traceback; other HTTP failures remain warnings and should be investigated.
- A `network_error` record should be correlated with the update and retry logs; it does not by itself prove that an update was lost.

## Local repeatability checks

Run the unit suite before and after a staging smoke test:

```powershell
& .\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The test suite verifies callback acknowledgement ordering, safe timing logs, draft switching, batch submission, restart recovery, and process locking. No test requires a Telegram token or sends a real message.
