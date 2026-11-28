---
name: wbpsc-question-batches
description: Prepare the next validated WBPSC Clerkship Telegram quiz batch from the user's local exam materials when asked to generate or refresh the question bank.
metadata:
  short-description: Build a Clerkship quiz batch
---

# WBPSC Clerkship question batches

Use this skill when the user asks for another batch for the WBPSC Clerkship quiz bot.

## Project locations

- Bot repository: `C:\Users\maina\source\wbpsc-clerkship-quiz-bot`
- Source materials: `G:\My Drive\Telegram`
- Existing starter bank: `data/question_bank.json` in the repository
- New batches: `data/batches/batch_NNN.json` in the repository

## Workflow

1. Inspect the current bank and every existing batch. Read the project README and instructions before editing. Preserve the existing schema and assign question IDs that do not collide with any existing IDs, continuing the `Q001` sequence.
2. Review the available exam PDFs in the Telegram materials folder. Prefer recent WBPSC Clerkship papers, mocks, and answer keys. Use older materials for overlapping syllabus topics where they add useful variety. Avoid copying question wording verbatim; create clear exam-style MCQs grounded in the materials.
3. Prepare 50 questions by default, with varied coverage across English, Arithmetic, and General Studies. If the user requests a different size or topic mix, follow that request. Include four plausible options, one defensible correct answer, a concise explanation, and the source PDF filename for every item.
4. Check answer keys against the provided answer keys or reliable references. Browse when a factual explanation is uncertain, time-sensitive, or unsupported by the local materials. Record the source filename in `source`; add a `verification_source` URL when online verification materially supports the answer.
5. Save a new batch file only. Use the next available sequential filename, such as `batch_002.json`, and the bot schema:

   ```json
   {
     "title": "WBPSC Clerkship Practice Batch 2",
     "version": 2,
     "prepared_on": "YYYY-MM-DD",
     "question_count": 50,
     "notes": "New paraphrased MCQs with checked answers and explanations.",
     "questions": []
   }
   ```

   Each question must include `id`, `section`, `topic`, `prompt`, `options`, `answer`, `explanation`, and `source`. Use the existing bank's section names and option format. Do not edit old batches or the starter bank to insert a new batch.
6. Validate the resulting JSON, required fields, unique IDs within the complete bank, answer membership in the options, and the declared question count. Re-read the saved file and report the batch filename, number of questions, topic coverage, and any notable source or answer limitations.
7. The running bot checks for new batch JSON as Telegram updates arrive. Save directly into this local repository folder when available; otherwise commit or sync the batch to the bot laptop first. The existing bot log reports loaded question totals. Do not add source PDFs, answer-key dumps, Telegram credentials, or the SQLite learner database to Git.

## Boundaries

- Do not claim the bot has loaded a batch unless the file is present in its configured local batch folder and a subsequent Telegram update causes it to reload.
- Do not expose answers in learner-facing question prompts; the bot reveals them after the learner completes the set.
- Keep source attribution attached to every question so the bot can display the PDF filename.
