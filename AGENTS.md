# WBPSC Clerkship quiz bot: project instructions

Read this file before changing the bot or generating a question pack. It captures the durable project decisions so work can continue in a fresh Codex session.

## Purpose and users

- This is a local Telegram quiz bot for WBPSC Clerkship Part-I practice.
- The owner runs it on a Windows laptop; the owner and approved learners use separate Telegram accounts and histories.
- The process must stay running and the laptop must be online for Telegram practice.
- The owner may ask Codex to prepare new question packs from the local Telegram materials at `G:\My Drive\Telegram`.
- Access approval, attempts, completed sessions, and navigation checkpoints are stored separately per Telegram user ID. There is no admin command to inspect another user's checkpoint; do not merge learner progress.

## Keep question packs separate from practice batches

These terms have different meanings in this project:

- **Question pack**: a JSON file containing a corpus of roughly 50–500 questions. The starter file is `data/question_bank.json`; additional packs go in `data/question_packs/pack_NNN.json`. Pack filenames have their own sequence (`pack_002.json`, `pack_003.json`, ...).
- **Practice batch**: the configured number of questions sent together in one Telegram quiz. It defaults to five and is controlled by `QUIZ_LENGTH`; practice batch numbers are generated from the combined, ordered question corpus and are independent of pack numbers.

Questions are read in this order: starter bank, then question-pack files in numeric filename order. The combined list is partitioned sequentially into groups of `QUIZ_LENGTH`. With the default of five, 50 questions produce practice batches `[1, 10]` with no pending questions. Setting `QUIZ_LENGTH=4` or `QUIZ_LENGTH=1` changes the batch size and preload count; `QUIZ_LENGTH=8` retains the earlier eight-question grouping. Do not drop trailing questions, mix up pack IDs and practice-batch IDs, or reorder existing packs/questions after learners have started practicing. Append new packs to preserve practice-batch numbering.

`/next` is the only command that unlocks a future practice batch, one step at a time. Each learner has a current checkpoint and a highest-unlocked batch. `/previous` moves the checkpoint back one step; `/goto N` can jump only within that learner's unlocked history. `/history` reports the generated range like `[1, 6]`, that learner's unlocked range, and any pending question count.

After a learner submits a batch, the result message offers **Yes** or **No** buttons. **Yes** performs the same one-batch advance as `/next`; **No** leaves the learner at the current checkpoint. The choice is persisted per completed session so duplicate callback delivery cannot advance more than once. `/next` remains the fallback when the prompt is dismissed or unavailable.

## Question quality and source material

- Use recent WBPSC Clerkship papers, mocks, and answer keys first; older materials are useful for common syllabus topics.
- Produce clear exam-style MCQs with four plausible options, one correct answer, a concise explanation, and the source PDF filename in each question's `source` field.
- Check answers against the supplied key or reliable references. Browse when an explanation is uncertain or may have changed; record a `verification_source` URL when it materially supports the answer.
- Prefer paraphrasing over reproducing source questions verbatim. Keep topics varied across English, Arithmetic, and General Studies. Because the bot groups questions sequentially, interleave section/topic questions so each configured practice batch is mixed rather than section-clustered.
- Never reveal the answer in the question prompt. The bot gives answers and explanations after the learner completes the batch.

## Code structure and commands

- Python package source lives in `src/clerkship_bot/`: configuration, question-bank loading, SQLite persistence, Telegram API, quiz service, and application runner are separate modules.
- Install locally in editable mode with `python -m pip install -e .`; run with `python -m clerkship_bot`.
- Install development tools with `python -m pip install -e ".[dev]"` or `python -m pip install -r requirements-dev.txt`.
- Run unit tests with `python -m unittest discover -s tests -v`.
- Keep runtime dependencies empty unless a real runtime need is established. Telegram polling uses the Python standard library.
- The bot reloads question packs when Telegram updates arrive. A new local pack is active on the next update; no restart is needed. Invalid packs and duplicate question IDs are logged and skipped.
- Expected Telegram transport failures must be classified, logged as concise retryable warnings, and retried without learner-facing exception details. Unexpected per-update exceptions must be logged with a traceback to the rotating local log, reported to the learner with a safe reference ID, and sent to the owner as a Telegram notice. Never expose exception text or credentials to learners. Telegram/network outages may prevent bot-side notices; log and retry them.
- The terminal shows short warning/error summaries only; tracebacks and detailed application records go to the rotating local log under `logs/`. Use `LOG_LEVEL=DEBUG` only when investigating timing or update behavior, and never commit or share the log without checking it for operational details.

## Data and secrets

- `.env` contains the Telegram token and numeric admin ID; never display, commit, or send secrets.
- SQLite learner data under `data/bot_state.sqlite3` is local and ignored by Git.
- Active sessions and learner checkpoints survive a normal process restart; on startup, interrupted private-chat batches are resent so learners can continue. A code update may discard only in-memory delivery state, not the SQLite database.
- Do not add the original PDFs, learner database, or `.env` to the repository. The private repo contains the prepared question/answer bank.
- Keep `.venv`, build artifacts, and test caches out of Git.

## Checkpoint commits and remote sync

- At each coherent, tested stage of work, create a focused Git commit that includes the related code, tests, documentation, and configuration changes.
- Push coherent checkpoint commits to the configured remote branch after committing, unless the owner explicitly asks to keep the work local.
- Before committing, inspect `git status`, review the diff, run the relevant tests, and confirm that secrets, `.env`, the learner database, and generated artifacts are not staged.
- Preserve unrelated local changes; do not reset, overwrite, or replace the working tree with the remote copy.
- Report the commit and push result, including any files intentionally left uncommitted or any push failure.

## Bot setup and admin actions

- The bot is discoverable by username, but only the owner and manually approved Telegram IDs can practice.
- A learner sends `/myid`; the owner approves them in the bot chat using `/allow <numeric-id>`.
- The bot warns the learner and messages the owner when their unanswered corpus has 16 or fewer questions. The owner then invokes `$wbpsc-question-batches` to create the next pack.
- The bot is unavailable while the laptop is asleep, offline, or the process is stopped.
