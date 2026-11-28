# Generate the next question batch

Use the `wbpsc-question-batches` Codex skill when the current bank is running low or you want to add more practice questions.

## Run the skill

1. Open the bot project in Codex Desktop. The skill is included at `.agents/skills/wbpsc-question-batches/SKILL.md` and is also installed in the owner's local Codex skills folder.
2. Start a Codex chat with access to the local Telegram materials folder and this repository.
3. Ask Codex to run the skill, for example:

   > `$wbpsc-question-batches Generate the next batch of 50 questions.`

   You can request a smaller batch or specify topics instead.

4. Codex reviews the available exam materials, checks that IDs do not collide with existing questions, and saves a new JSON batch under `data/batches/` (for example, `batch_002.json`). Each question includes its source PDF filename.
5. Review the saved batch and have Codex commit/push it if you want the repository to carry it to another computer.

The starter bank is Batch 1. Each later file's number becomes its batch number. In Telegram, use `/batches` to see the list, `/batch 2` to start an 8-question set from Batch 2, `/next` for a mixed set across the bank, or `/previous` to repeat your last completed set.

## Have the bot load it

The bot scans `data/batches/*.json` when it handles Telegram updates. If Codex saved the file in the same local project folder from which the bot is running, the bot will load it on the next incoming Telegram message without restarting. If the batch was only pushed to GitHub or saved elsewhere, sync/copy it into this laptop's `data/batches/` folder first.

## On another Codex account or computer

The repository contains the skill instructions, but Codex skills are installed per user. Copy `.agents/skills/wbpsc-question-batches/` into that user's `.agents/skills/wbpsc-question-batches/` directory, then restart Codex or open a new chat if the skill is not available. That user also needs access to the source PDFs and repository.

## Optional skill format validation

The `requirements-dev.txt` file contains PyYAML for the Codex skill format validator. From the project folder, create and prepare the local virtual environment with:

```powershell
py -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
```

Then run the `quick_validate.py` script from the installed Codex `skill-creator` tools, passing the local `wbpsc-question-batches` skill folder. Its exact location may vary by Codex installation. Validation checks the skill file format; it does not review generated question accuracy.
