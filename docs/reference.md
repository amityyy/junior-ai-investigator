# Feature and command reference

Details behind the [README](../README.md) quick start: every command, the review features, the public knowledge base, assessment generation and the event log. Commands run from the repository root in PowerShell; on macOS or Linux use `.venv/bin/python` instead of `.\.venv\Scripts\python.exe`.

## Development mode

Run the backend as above, then start Vite in a second terminal:

```powershell
npm --prefix .\frontend run dev
```

Open <http://127.0.0.1:5173>. Vite reloads the UI on save and forwards `/api` to `http://127.0.0.1:8000`; set `INVESTIGATOR_API_ORIGIN` to point it elsewhere. Add `--reload` to the uvicorn command to restart the backend on Python changes.

## Check the referral file and the counting rule

The supplied 50-case file is `data/sample_cases.csv` (set `INVESTIGATOR_REFERRALS_CSV` to use another), then run:

```powershell
.\.venv\Scripts\python.exe -m investigator baseline
.\.venv\Scripts\python.exe -m investigator baseline --input .\tests\fixtures\referrals\edge_cases.csv --cases
```

The command validates every cell, then prints validation issues, rule-baseline risk bands, baseline lanes with their row amounts, and safety holds. `--cases` adds one line per case. A file that cannot be used (missing, empty, wrong headers, missing or repeated case IDs) exits with status 1 and lists every problem. A bad value in one cell is reported as missing or invalid on that case and is never read as 0. The counting rule never sets a lane and the AI never sees it: it is the labeled rules-only fallback when a draft fails, and an evaluation baseline to compare the AI against. Its prototype cutoffs are in `src/investigator/rules/cutoffs.py`. See [ADR 0012](adr/0012-ai-signal-guide-and-concern-threads.md).

## Upload a document to a case

With the backend running and the referral file available, upload a PDF, TXT, CSV, PNG or JPG (up to 10 MB and 20 pages), then open a page:

```powershell
curl.exe -F "file=@corrected-invoice.pdf" -F "category=invoice" http://127.0.0.1:8000/api/cases/C1050/documents
curl.exe http://127.0.0.1:8000/api/cases/C1050/documents/doc-1/pages/1
```

- **Response:** the upload returns `201` with the document record. It returns `200` with `"duplicate": true` if this case already has the same file.
- **Warnings:** the record warns when the text mentions a different claim number, or when a page has no text (images and scans are stored but marked **Text not extracted: needs live mode**).
- **Claim association:** an upload naming only a different claim remains available for manual review, but its pages are excluded from chat and reassessment evidence. An unnumbered document or one naming both claims can still be read as unverified, investigator-supplied evidence.
- **Effect on the case:** uploading never changes an assessment, review status or safety hold.
- **Storage:** originals are stored under `INVESTIGATOR_DOCUMENTS_DIR`, and a document is readable only through the case it was uploaded to.
- **Other endpoints:** `GET /api/cases/{id}/documents` lists the uploads (or `unavailable/not_supplied` when there are none). `.../documents/{doc}` lists the pages with their `D` citations, and `.../documents/{doc}/file` downloads the original.

## Review cases in the workspace

Load the assessments first ([Prepare assessments](#prepare-assessments); without a key, run `load-replay`), then open <http://127.0.0.1:8000>. With no batch loaded, the workspace says **No assessments loaded yet** instead of showing placeholder cases. Everything below works without an OpenAI key.

- **Morning briefing:** computed from the prepared queue with no model call. It shows the AI's calls, lane counts, the calls to read before trusting them (a Low call held because a duplicate or overlap flag is set, or a low-confidence call), data to check (such as the claim number shared by C1001 and C1031, worded the same for both cases), review progress and a link to the signal guide. Every count links to the filtered queue.
- **Signal guide:** how the AI read the ten signals for this batch before assessing any case: each signal's role (primary, supporting, context only), where it matters, its innocent explanations, what would make it more concerning, which signals it is counted once with, and how signals combine. The code-computed facts it read are folded below. Add a note to disagree or add context; notes change nothing now and the next guide reads them (`GET /api/signal-guide`, `POST /api/signal-guide/notes`).
- **Queue:** Priority review and Verify next, the cases that need a full look, plus a **Read before trusting the call** filter that lists every lane. Quick review keeps its own page: in the queue it is one card with its counts, a link to Quick review and a folded list of every case in it. Each row shows the claim amount, the call and risk, a low-confidence badge, the summary, holds and review status, and the ten screening signals side by side as colored cells showing how the AI used each one (drives the call, supports, discounted, not weighed, missing), so cases compare at a glance. Within a risk level, the case with the stronger concern thread comes first, then the one whose call rests on more signals. The call and confidence show what they mean on hover and in **Trust and limits**.
- **Case page:** four sections. The header shows the call, claim facts (number, amount, date, state), the strongest concern thread, the next action and any safety holds with links to related cases.
  - **Overview:** each block is tagged **AI draft** or **Your review**. The summary; **Why the AI flagged this**: each concern thread with its strength, what its signals suggest, how it could also be innocent, and its key signal values as citations; then, folded, **All signals**: each value, how it compares with similar cases (for example "Higher than 14 of 18 other in-home cases · median 6 a week"), how the AI used it and its reason; **Confirm the AI's findings** (accept or reject); **Suggested next steps** and what would change the call; and **Trust and limits**: confidence and its reason and which sources were never checked, with what code checked, the signal guide read, the call's meaning and the model and prompt folded below. The record that settles each thread is on **Reasoning**.
  - **Reasoning:** **Competing hypotheses**, best fit first and marked as unverified, each with the evidence for and against and the record that would decide it; the overall case for a concern sits under the best concerning hypothesis and the case against under the best legitimate one. Then how public guidance shaped the checks, and every supplied field exactly as in the referral file.
  - **Documents:** uploads, reassessment, and a source table that keeps "not connected", "nothing provided yet" and "checked, no matching records" apart. **Decision & records:** the decision, notes, history, the records request (its full text folded behind a one-line summary; **Request records** opens it) and the assessment versions (folded).
  - Citations open beside the case: `E` the supplied value, `D` an uploaded page (labeled investigator-supplied), `K` the public passage (labeled as guidance, never proof of a case fact), `N` a note. `E`, `D` and `K` resolve through `/api/cases/{id}/citations/{citation_id}`. Peer billing always reads as a signed difference, such as "143% above".
  - **Ask this case** sits beside the case; see [Ask a case and reassess](#ask-a-case-and-reassess). Without live AI and with no saved thread it is a one-line note.
- **Review:**
  - Accept or reject each AI finding; rejecting needs a short reason. The latest verdict counts, and verdicts never change the case status.
  - Notes are saved with a timestamp and never change the status.
  - A decision is **Awaiting evidence**, **Escalated for review** or **No further SIU work**, always with a reason. The AI's recommended action preselects the matching status; closing needs confirmation. Suggested reasons for the chosen status fill the box in one click and stay editable; the save button says what is still missing.
  - Every verdict, decision, lane move and draft save names the assessment on screen. If that assessment is no longer current, the save returns `409 stale_assessment` and nothing changes.
  - Closing a case with a shared claim number or an input to check (C1001, for example) returns `409 review_blocked`, on screen and on the server.
- **Quick review:** one eligible case at a time, with a code-built checklist (no safety hold, closing allowed, no duplicate or overlap flag set), every signal's value and how the AI used it (the ones the AI's reasoning cites are marked) and why it might not be safe to close. Click a signal or document page to inspect the source without leaving the review. Give a short reason before closing: suggested reasons say plainly "I agree with the AI: low risk" and why (the first names up to two of the case's own values), fill the box and stay editable. **Agree: close, no further SIU work** closes it; **Disagree: move to the queue** sends it to Verify next with a reason ("I disagree with the AI: …"); or skip it. Look up any case ID to see why it is not there. Every 10th Quick review closure is marked **Second look**.
- **Records request:** a template filled by code: safety-limit checks first, then the **records to request** (the record that would decide each AI explanation, and each unconnected source named as not connected), kept apart from the **checks for the investigator** (the recommended steps, which are not part of the request), what each result would mean, only the findings you accepted, and your notes labeled as your report. Until you save a version it follows your verdicts and notes. Edit it, save versions, download it as Markdown. Nothing is sent from the app.

Verdicts, decisions, notes and drafts are stored in `INVESTIGATOR_SQLITE_PATH` and survive a restart. The endpoints are `GET /api/cases/{id}/review`, `POST .../findings/{finding_id}/decision`, `POST .../notes`, `.../disposition`, `.../lane-override`, and `GET`/`POST .../records-request`. See [ADR 0010](adr/0010-human-review-records-and-save-time-safety.md).

## Public knowledge base

The AI retrieves approved public guidance before judging a case. Guidance explains how to interpret and check a signal; it is never evidence about a case. The versioned bundle in [`data/knowledge/`](../data/knowledge/manifest.json) holds 35 passages from eight U.S. federal sources (CMS, HHS OIG, ACL and the U.S. Code), each with its scope, plus 10 signal cards and 5 scheme cards whose fields are labeled **Source-backed**, **Prototype assumption** or **Gap**.

1. Run PostgreSQL 15 or newer with the [pgvector](https://github.com/pgvector/pgvector) extension available, either a native install or any pgvector-enabled server such as the `pgvector/pgvector:pg17` image. Create an empty database. `init-knowledge` runs `CREATE EXTENSION IF NOT EXISTS vector`, so the first run needs a role allowed to create it.
2. Point `DATABASE_URL` at it and load the bundle. This never calls a model:

   ```powershell
   $env:DATABASE_URL = "postgresql://USER:PASSWORD@127.0.0.1:5432/investigator"
   .\.venv\Scripts\python.exe -m investigator init-knowledge --bundle data/knowledge
   ```

   Rerunning replaces the corpus with the bundle's contents. The database records the bundle's fingerprint, and search refuses a database loaded from a different bundle.
3. Try a search with generic words. Queries containing digits are rejected so case IDs, claim numbers and values never leave the app:

   ```powershell
   .\.venv\Scripts\python.exe -m investigator search-knowledge "duplicate payment same service date" "corrected claim reversal"
   ```

**Embeddings ship with the bundle.** `data/knowledge/embeddings.json` holds `text-embedding-3-small` vectors (1536 dimensions) for every passage, so loading needs no key. Hybrid search also embeds each query, which needs `OPENAI_API_KEY` at search time; without it, or if the embedding call fails, results are labeled `keyword_only` with the reason. After editing passages, rebuild with `python -m investigator embed-knowledge`, recalibrate (below) and rerun `init-knowledge`. See [ADR 0008](adr/0008-knowledge-bundle-and-visible-degradation.md) for every result status.

**Measure and calibrate retrieval.** [`data/knowledge/evaluation/queries.json`](../data/knowledge/evaluation/queries.json) holds 36 exact, paraphrased and unrelated questions: 24 for tuning and 12 held out. With the bundle loaded:

```powershell
.\.venv\Scripts\python.exe -m investigator evaluate-knowledge --report data\knowledge\evaluation\report.md
```

The command prints how many cases keyword-only, semantic-only and hybrid search pass on each split. Semantic and hybrid rows need embeddings and a key. With `--calibrate --write`, it chooses the keyword minimum (distinct query terms a passage must share) and the cosine cutoff together on the tuning split only, stores them in the manifest and marks them calibrated. That changes the corpus fingerprint, so rerun `init-knowledge` afterwards. The [latest report](../data/knowledge/evaluation/report.md) is committed with the bundle.

## Prepare assessments

The app shows a saved batch of assessments; opening or browsing a case never calls the model.

**Generate a batch** (needs `OPENAI_API_KEY` and `OPENAI_MODEL`; set `DATABASE_URL` to a loaded knowledge base so guidance is retrieved first):

```powershell
.\.venv\Scripts\python.exe -m investigator assess --export
```

First, `assess` writes the batch's **signal guide**. Code computes facts from the referral file (how each number spreads per care setting, how often each flag is set, which signals move together), and the model reads them, with investigators' notes on earlier guides, and decides each signal's role, where it matters, its innocent explanations, which signals overlap and how they combine. Code checks the guide (every signal once, at least one primary, numbers only from the facts, plain words); a failed guide is retried once, and a second failure stops the run with nothing saved.

Then, for each case, `assess` works in this order:
1. Retrieves public guidance using generic terms, chosen from the set flags and the values that sit highest in their care setting.
2. Asks the model for a structured draft with a medium reasoning effort. The schema lists the analysis before the call: signal weights, then **concern threads** (signals read together as one possible concern, with its innocent explanation, deciding record and strength), then findings and explanations, then the risk level. The case evidence (values and where each sits among same-setting cases), the signal guide and the public guidance go in as separate inputs. No cutoff, checklist level or rule band is ever included.
3. Checks the draft in code: citations, numbers, factual wording about the signed peer-average comparison, plain words, a triage call that matches the risk level and the best-fit explanation, and a risk level that follows the strongest thread, with every signal that drives the call and every set duplicate or overlap flag read in a thread. A rejected draft is retried once, with the failed checks listed for the model to fix.
4. If the draft still fails, saves a labeled **rules-only fallback** (the counting rule's band) with the reason. Fallbacks are counted separately.
5. Saves the batch and its guide to SQLite.

`--export` also writes the replay to `data/assessments/replay.json`. Without a key, the command prints `Blocked` and changes nothing. Use `--cases C1050 C1037` to try a few cases, `--no-guidance` to skip retrieval, and `--concurrency` to limit parallel model calls (default 4). A `--cases` run saves that partial batch as the current one, so point `INVESTIGATOR_SQLITE_PATH` at a scratch database first to keep your loaded demo.

**Open the replay without a key:**

```powershell
.\.venv\Scripts\python.exe -m investigator load-replay
```

Loading checks that the replay has one draft per case, was made from the current referral file, prompt, draft schema, playbook, knowledge corpus and signal-guide prompt, that every draft read the replay's signal guide, and that every citation resolves. Otherwise it refuses and says how to regenerate. If the referral file changes after a batch is loaded, the queue reports `assessments_not_ready` (`stale_batch`) instead of showing drafts made from different data.

**Grade against the golden cases.** [`data/evaluation/golden_cases.json`](../data/evaluation/golden_cases.json) writes down the expected *ranges* for the design plan's worked cases (C1001, C1015, C1022, C1024, C1031, C1037, C1042, C1050), plus C1006, C1023 and C1036, which test the peer comparison, distance in residential care and a case with every flag set:

```powershell
.\.venv\Scripts\python.exe -m investigator evaluate-assessments
.\.venv\Scripts\python.exe -m investigator evaluate-assessments --compare-guidance
.\.venv\Scripts\python.exe -m investigator evaluate-assessments --runs 3
.\.venv\Scripts\python.exe -m investigator evaluate-assessments --counterfactuals
```

- **First command:** grades the loaded batch with no model call, then prints how often the AI drove, supported or discounted each signal, the strongest thread per case and where the AI differs from the counting rule.
- **Second command:** reruns the golden cases with and without retrieved guidance, holding the model, prompt and evidence constant. It needs a key.
- **Third command:** reruns the golden cases three times and reports whether each case's risk level and call stay the same, and how many drafts pass. It needs a key and saves nothing.
- **Fourth command:** for each item in [`data/evaluation/counterfactuals.json`](../data/evaluation/counterfactuals.json), changes one or two inputs of a real case (for example clearing C1006's duplicate and overlap flags), reruns the case and its original with the same guide, and checks the call moves the expected way. It needs a key and saves nothing.
- The live modes reuse the loaded batch's signal guide, so only the cases vary.
- **What the grading covers:** code checks the risk range, which signals drive or are discounted, the hypotheses, whether the next check names a record, and prohibited claims, such as reading an above-peer amount as near or below the average. A prohibited phrase inside a conditional ("if billing were near the peer average") does not count. Reading the drafts is still needed to judge reasoning. The latest results are in [`data/evaluation/report.md`](../data/evaluation/report.md).

## Ask a case and reassess

Both need `OPENAI_API_KEY` and `OPENAI_MODEL`. Set `DATABASE_URL` to a loaded knowledge base if replies should be able to search public guidance. Without a key, the saved thread stays readable.

| Route | What it does |
|---|---|
| `GET /api/cases/{case}/chat` | The case's thread, including version markers |
| `POST /api/cases/{case}/chat` | Asks about the assessment on screen, with optional uploaded document IDs |
| `POST /api/cases/{case}/reassessments` | Makes a fresh AI assessment as the next version |

- **In the panel:** suggested questions are built from the case (its risk, any duplicate or overlap flag, its strongest concern). A reply shows plain text without raw citation IDs, its sources folded behind **Sources (n)**, a suggested step only when the question asks what to do next, and an unconnected source only when the question or answer is about it.
- **What a reply does:** it explains that exact saved version. It may read this case's evidence, documents, sources, playbook checks and public guidance through read-only tools. Public passages the reply cites are saved with the turn and still open when live search is off.
- **Failures:** a reply that cites another case, cites something it did not read, or states a prohibited conclusion is rejected. The API then returns a retryable error and saves nothing.
- **Reassessment:** it reads eligible uploaded pages as investigator-supplied evidence and saves version n+1 and its `v1 -> v2` marker together. It returns `409 stale_assessment` if another version became current before the save. Earlier versions and review status never change. A move from Quick review to Verify next never hides a reassessment in Priority review.

**Demo documents** for the walkthrough are SYNTHETIC PDFs built from the referral file's claim numbers, committed in `data/demo/`. To regenerate them:

```powershell
.\.venv\Scripts\python.exe -m investigator demo-documents
```

`C1006-payment-history.pdf` (SYNTHETIC, added by hand, not by `demo-documents`) shows claim LTC-2035578 submitted twice and paid once, the second submission voided. Uploaded to C1006 as a payment record and reassessed with `gpt-5.4-mini`, C1006 moved from high to moderate while the overlap and billing-pattern concerns stayed open.

Upload `C1050-corrected-invoice.pdf` to C1050, ask whether it changes the duplicate-billing concern, then reassess. In a live check with `gpt-5.4-mini`, the reply cited the invoice page and reassessment moved C1050 from moderate to low. A later question about v1 still explained v1.

## Read the event log

The backend and the CLI write one JSON line per event to stderr. Set `INVESTIGATOR_LOG_FILE` to keep the same lines in a file. Each line has an `event` name, the `request_id` when it came from an HTTP request, and IDs, labels, counts and timings, never note, chat or document text.

| Event | Written when | Answers |
|---|---|---|
| `assessment.case_completed` | Batch triage finishes a case | AI draft or rules-only fallback, risk, triage call, the counting rule's band and whether they agree, lane, holds, guidance used, attempts and time |
| `assessment.attempt_failed` | A model call fails or a draft fails the checks | Which check or error, and whether it was retried |
| `assessment.guide_completed` | The signal guide passes its checks | Guide ID, attempts, notes read, primary signals, model, time |
| `assessment.guide_attempt_failed` | A guide attempt fails | Attempt, reason, the first problems |
| `assessment.batch_completed` | `assess` finishes | Draft and fallback counts, differences from the counting rule, signal guide ID, total time |
| `conversation.turn_completed` / `conversation.turn_failed` | A case question is answered or gives up | Which assessment version was asked about, cited kinds, tool calls, sources checked |
| `assessment.reassessed` / `assessment.reassess_failed` / `assessment.reassess_stale` | Reassessment saves, fails or is refused | Old and new version and risk, uploaded pages read |
| `review.finding_decided`, `review.note_added`, `review.disposition_saved`, `review.lane_overridden`, `review.records_request_saved` | An investigator saves a review action | The human decision next to the AI call it was made against |
| `review.write_blocked` / `review.stale_write_rejected` | A safety limit or an out-of-date screen refuses a write | Which hold or which current version |

For example, after `assess` with `INVESTIGATOR_LOG_FILE=.local\events.jsonl`, count fallbacks by reason:

```powershell
Get-Content .local\events.jsonl | ConvertFrom-Json |
  Where-Object event -eq 'assessment.case_completed' |
  Group-Object kind, fallback_reason | Select-Object Count, Name
```
