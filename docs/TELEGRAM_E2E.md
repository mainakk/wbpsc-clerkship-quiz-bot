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
2. Send `/history`; record the displayed batch range, unlocked range, and learner checkpoint.
3. Send `/next`; verify that five question messages are preloaded and that the source label appears before the first question title.
4. Click one answer and record the time from click until the selection mark or Telegram callback toast appears.
5. Click a different answer for the same question; verify that the selection moves and that no new question is sent.
6. Choose answers for the remaining questions and press **Submit batch**.
7. Verify that the result message contains the score and explanations only after submission, followed by **Yes** and **No** buttons.
8. Choose **No** and verify no new batch starts; submit another batch and choose **Yes**, then verify exactly one next batch starts. Repeating the same callback must not advance twice.
9. Repeat `/history`, `/previous`, and `/goto N` for an unlocked batch; verify that a future locked batch cannot be opened directly.
10. Stop and restart the staging process while a batch is active; verify the batch is resent and the drafts remain available.

### Recorded staging run

The staging smoke test on 2026-11-28 passed the real Telegram Desktop interaction path: `/start`, `/next`, five-question preload, answer selection, and answer switching. The staging log contained no warnings, errors, tracebacks, timeouts, or lock failures.

Observed API timings were:

- Individual `sendMessage` calls: approximately 0.48–0.58 seconds each.
- `answerCallbackQuery`: approximately 0.54 seconds.
- `editMessageReplyMarkup`: approximately 0.49–0.52 seconds.
- One answer update end-to-end: approximately 1.12 seconds.
- Preloading five questions: approximately 3.75 seconds total because it sends several Telegram messages sequentially.

This indicates that a 0.5–1 second pause after tapping an answer is user-visible and is primarily Telegram/network/API round-trip time, not evidence by itself of slow local question or database processing. The draft-selection design still avoids sending the next question after every answer; only the callback acknowledgement and selected-mark update need to cross Telegram. Treat a long `telegram_update` with short API calls as a local investigation, and a long `answerCallbackQuery` or `editMessageReplyMarkup` as a Telegram/network investigation.

### Evidence collection

Keep the console at warning/error level during normal operation. For a timing investigation, set `LOG_LEVEL=DEBUG` in `.env.staging`, restart only the staging process, and inspect the local log without sharing its contents:

```powershell
$logPath = 'logs/staging-clerkship_bot.log'
Select-String -Path $logPath -Pattern 'telegram_api|telegram_update|network_error|network_timeout|traceback' |
    Select-Object -Last 100
```

Record the test date, bot environment, client action, perceived delay, and the matching `duration_ms` values. Do not copy `.env.staging`, tokens, learner database contents, or unrestricted logs into an issue or chat. Stop the staging process after the run if it is no longer needed; keep its database when restart recovery is being tested.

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
- A `network_error` or `network_timeout` record should be correlated with the update and retry logs; it does not by itself prove that an update was lost.

## Local repeatability checks

Run the unit suite before and after a staging smoke test:

```powershell
& .\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The test suite verifies callback acknowledgement ordering, safe timing logs, draft switching, batch submission, restart recovery, and process locking. No test requires a Telegram token or sends a real message.
