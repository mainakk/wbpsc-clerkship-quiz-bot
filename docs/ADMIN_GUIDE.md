# Bot admin guide

This guide is for the bot owner. Learner access, attempts, quiz sessions, and progression checkpoints are stored separately by Telegram user ID.

## Access and normal operation

- Keep the bot process running and the laptop online while learners practice.
- A learner opens the bot, presses **Start**, sends `/myid`, and shares the numeric ID with you.
- Approve them from your own bot chat with `/allow <telegram-ID>`.
- `/history` shows the question batches currently generated from the loaded question packs. Each learner's unlocked history and current checkpoint are shown separately.
- `/next` advances a learner by one batch. It is the only command that unlocks a new future batch.
- `/previous` moves back one step in the learner's unlocked history.
- `/goto N` jumps to a batch only if that learner has already unlocked it. Use `/goto N` to revisit a set; it starts a new quiz session for that fixed question group.
- Each option tap creates a draft marked with `✅`; learners can change drafts until they press **Submit batch**. The correct answer is still withheld until the batch is complete. After the explanations, learners can choose **Yes** to start the next batch or **No** to stop; `/next` remains available.

## Owner setup and responsibilities

- Keep `.env` private and set `TELEGRAM_BOT_TOKEN` plus the owner's numeric `ADMIN_TELEGRAM_ID`.
- Install the package in the repository's virtual environment with `python -m pip install -e .`.
- Start the bot with `python -m clerkship_bot` from the repository root. Keep the laptop awake, online, and the process running while learners practice.
- The owner is responsible for approving only known learner Telegram IDs, checking the diagnostic log when an error reference is reported, and keeping question sources and answer keys private.

## Owner commands for an approved learner

These commands are owner-only, use the learner's numeric Telegram ID, and operate on that learner's checkpoint. Any quiz started is delivered to the learner's Telegram chat and recorded under the learner's ID.

- `/admin_history <telegram-ID>` — read the learner's current batch, unlocked history, completed-session count, and whether a batch is active.
- `/admin_next <telegram-ID>` — advance the learner one batch. This is the only admin command that unlocks a new future batch.
- `/admin_previous <telegram-ID>` — move the learner back one batch and send that quiz to them.
- `/admin_goto <telegram-ID> <number>` — revisit a batch in that learner's unlocked history. It cannot skip ahead.

For example, `/admin_history 123456789` checks a learner's checkpoint; `/admin_goto 123456789 2` sends Batch 2 to that learner if they have unlocked it. If they have not, use `/admin_next 123456789` to move them forward one step.

Admin actions are recorded in the local SQLite `admin_actions` table with the acting admin ID, target learner ID, command, requested/started batch, outcome, and timestamp. The bot does not impersonate the learner in Telegram: it receives the admin command from the owner's account, sends any resulting quiz to the target learner, and keeps the audit record.

## Adding questions

When the bot warns that a learner's unanswered corpus is low, run the `wbpsc-question-batches` skill in Codex to create a new question pack. Save it under `data/question_packs/pack_NNN.json`. The bot reloads it on the next Telegram update. New packs append to the corpus and add future practice batches; each learner must still advance with `/next` before navigating to those batches.

The practice-batch size and preload count are controlled by `QUIZ_LENGTH` in `.env`; the default is 5. Use a smaller value such as 4 if the learner's device is easier to use with shorter batches. Use 8 for the earlier batch size, or 1 only when intentionally restoring one-question batches.

## Reload and restart

- Run only one bot process at a time. The bot creates an OS-level lock beside the SQLite database and exits with a clear message if another instance is already running.
- Learner progress, attempts, and active sessions are stored in SQLite. On restart, active batches are resent automatically and learners continue from their next unanswered question. Do not delete or replace `data/bot_state.sqlite3` during a code update.
- A valid local question pack becomes active on the next Telegram update; no restart is needed.
- If the process is stopped, restart it from the repository root with `python -m clerkship_bot`. The SQLite learner database keeps approvals, sessions, answers, checkpoints, and admin audit records.
- If code or configuration changes, stop the current process with Ctrl+C and start it again after checking `.env` and the console output.

## Errors

Unexpected errors are logged with a traceback in `logs/clerkship_bot.log`, with rotated backups when the file reaches its size limit. The VS Code terminal shows only concise warning/error summaries; traceback details stay in the diagnostic log. The affected learner receives a reference number and a prompt to contact you; you receive a Telegram notice with the reference and error type. Find the matching update ID in the diagnostic log. Set `LOG_LEVEL=DEBUG` in the private `.env` for deeper timing investigation; do not paste the log or `.env` into an issue because logs may contain Telegram IDs and operational details. Expected Telegram/network failures are classified as retryable warnings and retried without a traceback in the terminal. If Telegram or the internet is unavailable, the bot cannot send a Telegram alert; the diagnostic log records the polling failure and the bot retries.

Never share the bot token or commit `.env`, source PDFs, or the learner database. Keep the GitHub repository private because it contains answer keys.

## Troubleshooting

- If a learner cannot practice, confirm their numeric ID was approved and that the bot process and laptop have internet access.
- If `/next` reports no complete batch, inspect the loaded bank and pack files; trailing questions remain pending until enough new questions form a full set of `QUIZ_LENGTH`.
- If a learner reports an error reference, find the matching traceback in `logs/clerkship_bot.log` and do not send the exception text to Telegram.
- If Telegram stops responding, check the terminal for warnings/errors and the diagnostic log for polling/network details, restore connectivity, and leave the process running so polling can retry.
