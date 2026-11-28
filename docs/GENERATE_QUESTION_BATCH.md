# Generate the next question pack

Use the `wbpsc-question-batches` Codex skill when more exam questions are needed or the bot reports that the bank is running low. It creates question packs; the bot creates learner-facing practice batches using `QUIZ_LENGTH` (five by default).

## Run the skill

1. Open the bot repository in Codex Desktop or the Codex VS Code extension, with access to the Telegram materials folder at `G:\My Drive\Telegram`.
2. Invoke the skill and request a pack size. For example:

   > `$wbpsc-question-batches Generate a new question pack of 50 questions.`

   Ask for a different size (roughly 50–500) or topic mix when useful.

3. Codex reviews recent WBPSC Clerkship papers, mocks, and keys first, then uses older common-syllabus material for variety. It assigns globally unique question IDs and writes a new JSON corpus file such as `data/question_packs/pack_002.json`.
4. Review the resulting pack and its source filenames. If you want GitHub to carry the file to another laptop, have Codex commit and push it.

## How the bot uses a pack

The starter `data/question_bank.json` and added `pack_NNN.json` files form one ordered corpus. Pack numbers identify JSON files only. The bot turns the combined questions into numbered **practice batches** of `QUIZ_LENGTH` questions, starting at Batch 1. Practice-batch numbers are a separate sequence from pack numbers.

For example, 50 questions make six complete practice batches plus two pending questions. The bot reports the generated range as `[1, 6]` and says that two more questions are needed for Batch 7. The next pack appends questions; its first six questions combine with those two pending questions to form Batch 7. Existing batches remain stable as long as earlier packs and their question order are not changed.

Each learner has an independent checkpoint. `/next` is the only way to unlock the next future batch, one step at a time. `/previous` moves back one step; `/goto N` can jump only to a batch that learner has already unlocked. `/history` displays both the generated range and the learner's unlocked history.

The running bot reloads packs on the next Telegram update. If Codex wrote the pack in the same local repository folder the bot is using, no restart is needed. If the pack is only on GitHub or another computer, sync it into `data/question_packs/` on the bot laptop first.

## Codex skill on another account

The repository contains the skill definition at `.agents/skills/wbpsc-question-batches/SKILL.md`. Codex skills are installed per user; copy that skill folder into the other user's `.agents/skills/wbpsc-question-batches/` directory and open a new agent session. That user also needs access to the repository and source PDFs.

## Optional skill format validation

Install the development tools in the project's virtual environment, then run the installed Codex `skill-creator` tool `quick_validate.py` against the skill folder. Its path varies by Codex installation. The validator checks skill-file structure, not answer accuracy; run the bot's unit suite with `python -m unittest discover -s tests -v` to check pack loading, batch formation, service commands, and database migration.
