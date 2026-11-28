# WBPSC Clerkship question packs

Use this skill when the user asks to generate or refresh a question pack for the WBPSC Clerkship Telegram quiz bot.

## Project locations

- Bot repository: `C:\Users\maina\source\wbpsc-clerkship-quiz-bot`
- Source materials: `G:\My Drive\Telegram`
- Starter question corpus: `data/question_bank.json`
- Additional question packs: `data/question_packs/pack_NNN.json`

## Terms and workflow

1. Read the repository `AGENTS.md`, README, and current question bank. Inspect every existing pack. A **question pack** is a JSON corpus file; a **practice batch** is the learner-facing group of `QUIZ_LENGTH` questions (five by default). These have separate numbering.
2. Prefer recent WBPSC Clerkship papers, mocks, and answer keys. Use older materials for shared syllabus topics and variety. Avoid copying source wording verbatim.
3. Prepare 50 questions by default, unless the user requests another count (roughly 50–500 is expected) or topic mix. Vary English, Arithmetic, and General Studies. Order questions so each consecutive configured practice batch is mixed across sections/topics instead of placing a whole section together. Each question needs four plausible options, one defensible answer, an explanation, and the source PDF filename in `source`.
4. Check answers against provided keys or reliable references. Browse when explanations are uncertain, time-sensitive, or unsupported locally. Add `verification_source` when an online source materially supports an answer.
5. Continue globally unique IDs (`Q001`, `Q002`, ...). Choose the next pack filename, such as `pack_002.json`; pack numbers must not be confused with practice-batch numbers. The JSON shape is:

   ```json
   {
     "title": "WBPSC Clerkship Question Pack 2",
     "version": 2,
     "prepared_on": "YYYY-MM-DD",
     "question_count": 50,
     "notes": "Paraphrased MCQs with checked answers and explanations.",
     "questions": []
   }
   ```

   Every question must include `id`, `section`, `topic`, `prompt`, `options`, `answer`, `explanation`, and `source`. Use the current bank's option format and section names.
6. Save a new file under `data/question_packs/`; do not edit old packs or the starter file. Validate JSON syntax, fields, answer membership, declared count, and IDs against the entire combined corpus. Re-read the saved output.
7. The bot appends packs in numeric filename order and groups the combined ordered questions into sets of `QUIZ_LENGTH` (five by default). Remainders stay pending for the next pack, so no questions are lost. Existing pack content/order must remain append-only after learners start, to preserve batch numbers. Report the generated practice-batch range (`[1, max]`) and pending count. Per-learner progression is separate: only `/next` unlocks one new future batch; `/goto N` navigates within that learner's unlocked history, and `/history` reports progress.
8. If the bot reads this same local repository, it loads the saved pack on the next Telegram update. Otherwise sync the pack to the bot laptop. Never commit source PDFs, key dumps, `.env`, or the SQLite learner database.

Keep answers hidden in learner prompts; the bot shows them after each configured practice batch. Retain `source` so PDFs can be shown during practice.
