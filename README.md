# Junior AI Investigator

A local prototype that prepares flagged long-term care referrals for an insurance fraud investigator. The AI drafts an assessment for each case. The investigator reviews the evidence, challenges the AI and decides what happens next. See the [design plan](docs/design-plan.md) and the [PR roadmap and Copilot handoffs](docs/copilot-pr-handoffs.md).

> **Status: all seven roadmap PRs are in.** The prototype does the following:
> - Loads the 50 supplied referrals and validates every cell.
> - Shows a saved, code-checked AI assessment for each case (`gpt-5.4-mini-2026-03-17`, 50 AI drafts, 0 fallbacks; [evaluation](data/evaluation/report.md)).
> - Opens with a morning briefing and a queue split into lanes. Each case page shows its evidence, citations and the rule-baseline cross-check.
> - Lets the investigator accept or reject findings, add notes and decide the case. With a key, they can also ask the case questions, attach documents and reassess.
>
> The supplied CSV is synthetic (the assignment says so), so it and the replay are committed: the app runs fully without a key. The [write-up](docs/writeup/junior-ai-investigator.pptx) covers the product, architecture, trade-offs and human-in-the-loop design.

## Prerequisites

- Python 3.11 or newer (tested with 3.12)
- Node.js 22.12+, 24 or 26 (tested with 26.13) and npm
- No API key or Docker is needed to browse and review. Case chat and reassessment need an OpenAI key. PostgreSQL with pgvector (for example in Docker) is needed only for live public-guidance search; see the [public knowledge base](#public-knowledge-base).

## Run it

From the repository root in PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
npm --prefix .\frontend ci
npm --prefix .\frontend run build
.\.venv\Scripts\python.exe -m investigator load-replay
.\.venv\Scripts\python.exe -m uvicorn investigator.api:app --host 127.0.0.1 --port 8000 --no-access-log
```

Open <http://127.0.0.1:8000>. FastAPI serves both the built React app and `/api`, so a reviewer starts one process. `load-replay` loads the 50 saved AI assessments; the page then shows the morning briefing and queue with **Live AI off**. Interactive API docs are at <http://127.0.0.1:8000/api/docs>.

**To turn on case chat and reassessment**, set a key and model in the same shell before starting uvicorn:

```powershell
$env:OPENAI_API_KEY = "<your key>"
$env:OPENAI_MODEL = "gpt-5.4-mini-2026-03-17"
```

**Optional: public-guidance search.** For chat and reassessment to search public guidance, also start pgvector and load the bundle (see [Public knowledge base](#public-knowledge-base)), then set `DATABASE_URL`. Without it, replies say guidance is not connected.

**Suggested walkthrough (C1050):**
1. Open C1050 from the queue. The case workspace shows the queue on the left, the case in tabs (**Overview**, **Evidence**, **Findings**, **Documents**, **History & decision**), and **Ask this case** on the right.
2. Ask "Why this risk, and were payments checked?".
3. Attach `data/demo/C1050-corrected-invoice.pdf` (SYNTHETIC) and ask whether it changes the duplicate-billing concern.
4. Open the cited invoice page, then choose **↻ Reassess**. Overview then shows what changed since v1.
5. Accept or reject the findings on **Findings**, then use **Record decision** in the action bar.

Use `requirements.txt` instead of `requirements-dev.txt` to run the app without the test and lint tools. On macOS or Linux, use `python3 -m venv .venv` and `.venv/bin/python`.

### Development mode

Run the backend as above, then start Vite in a second terminal:

```powershell
npm --prefix .\frontend run dev
```

Open <http://127.0.0.1:5173>. Vite reloads the UI on save and forwards `/api` to `http://127.0.0.1:8000`; set `INVESTIGATOR_API_ORIGIN` to point it elsewhere. Add `--reload` to the uvicorn command to restart the backend on Python changes.

### Check the referral file and rule baseline

The supplied 50-case file is `data/sample_cases.csv` (set `INVESTIGATOR_REFERRALS_CSV` to use another), then run:

```powershell
.\.venv\Scripts\python.exe -m investigator baseline
.\.venv\Scripts\python.exe -m investigator baseline --input .\tests\fixtures\referrals\edge_cases.csv --cases
```

The command validates every cell, then prints validation issues, rule-baseline risk bands, baseline lanes with their row amounts, and safety holds. `--cases` adds one line per case. A file that cannot be used (missing, empty, wrong headers, missing or repeated case IDs) exits with status 1 and lists every problem. A bad value in one cell is reported as missing or invalid on that case and is never read as 0. The rule baseline is a second opinion and safety check, not the final priority; the cutoffs are in `src/investigator/rules/cutoffs.py`.

### Upload a document to a case

With the backend running and the referral file available, upload a PDF, TXT, CSV, PNG or JPG (up to 10 MB and 20 pages), then open a page:

```powershell
curl.exe -F "file=@corrected-invoice.pdf" -F "category=invoice" http://127.0.0.1:8000/api/cases/C1050/documents
curl.exe http://127.0.0.1:8000/api/cases/C1050/documents/doc-1/pages/1
```

- **Response:** the upload returns `201` with the document record. It returns `200` with `"duplicate": true` if this case already has the same file.
- **Warnings:** the record warns when the text mentions a different claim number, or when a page has no text (images and scans are stored but marked **Text not extracted: needs live mode**).
- **Effect on the case:** uploading never changes an assessment, review status or safety hold.
- **Storage:** originals are stored under `INVESTIGATOR_DOCUMENTS_DIR`, and a document is readable only through the case it was uploaded to.
- **Other endpoints:** `GET /api/cases/{id}/documents` lists the uploads (or `unavailable/not_supplied` when there are none). `.../documents/{doc}` lists the pages with their `D` citations, and `.../documents/{doc}/file` downloads the original.

### Review cases in the workspace

Load the assessments first ([Prepare assessments](#prepare-assessments); without a key, run `load-replay`), then open <http://127.0.0.1:8000>. With no batch loaded, the workspace says **No assessments loaded yet** instead of showing placeholder cases. Everything below works without an OpenAI key.

- **Morning briefing:** computed from the prepared queue with no model call. It shows the AI's calls, lane counts, AI-vs-rules disagreements, data to check (such as the claim number shared by C1001 and C1031), queue patterns and review progress. Every count links to the filtered queue.
- **Queue:** every lane, including Quick review, plus an **AI vs. rules** filter. Each row shows the call, risk and confidence, the summary and first step, holds and review status.
- **Case page:**
  - The call with its assessment ID, safety holds, case evidence and source availability.
  - **Why this call:** the case for and against side by side, signal weighting, ranked explanations with the record that would decide each, recommended checks (checks a safety hold requires come first), what would change the call, the rule comparison and the public guidance retrieved.
  - Citations open beside the case: `E` the supplied value, `D` an uploaded page (labeled investigator-supplied), `K` the public passage (labeled as guidance, never proof of a case fact), `N` a note. `E`, `D` and `K` resolve through `/api/cases/{id}/citations/{citation_id}`.
  - The **Ask this case** slot is ready for case conversation (PR #7).
- **Review:**
  - Accept or reject each AI finding; rejecting needs a short reason. The latest verdict counts, and verdicts never change the case status.
  - Notes are saved with a timestamp and never change the status.
  - A decision is **Awaiting evidence**, **Escalated for review** or **No further SIU work**, always with a reason. The AI's recommended action preselects the matching status; closing needs confirmation.
  - Every verdict, decision, lane move and draft save names the assessment on screen. If that assessment is no longer current, the save returns `409 stale_assessment` and nothing changes.
  - Closing a case with a shared claim number or an input to check (C1001, for example) returns `409 review_blocked`, on screen and on the server.
- **Quick review:** one eligible case at a time, with a code-built checklist and the case against closing: the strongest concerning explanation the AI considered, why it ranked lower, and "we do not know why the original system flagged this case." Confirm the closure, move the case to Verify next with a reason, or skip it. Look up any case ID to see why it is not there. Every 10th Quick review closure is marked **Second look**.
- **Records request:** a template filled by code: safety-limit checks first, the recommended checks, unconnected sources named as not connected, what each result would mean, only the findings you accepted, and your notes labeled as your report. Until you save a version it follows your verdicts and notes. Edit it, save versions, download it as Markdown. Nothing is sent from the app.

Verdicts, decisions, notes and drafts are stored in `INVESTIGATOR_SQLITE_PATH` and survive a restart. The endpoints are `GET /api/cases/{id}/review`, `POST .../findings/{finding_id}/decision`, `POST .../notes`, `.../disposition`, `.../lane-override`, and `GET`/`POST .../records-request`. See [ADR 0010](docs/adr/0010-human-review-records-and-save-time-safety.md).

### Public knowledge base

The AI retrieves approved public guidance before judging a case. Guidance explains how to interpret and check a signal; it is never evidence about a case. The versioned bundle in [`data/knowledge/`](data/knowledge/manifest.json) holds 31 passages from seven U.S. federal sources (CMS, HHS OIG, ACL and the U.S. Code), each with its scope, plus 10 signal cards and 5 scheme cards whose fields are labeled **Source-backed**, **Prototype assumption** or **Gap**.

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

**Embeddings ship with the bundle.** `data/knowledge/embeddings.json` holds `text-embedding-3-small` vectors (1536 dimensions) for every passage, so loading needs no key. Hybrid search also embeds each query, which needs `OPENAI_API_KEY` at search time; without it, or if the embedding call fails, results are labeled `keyword_only` with the reason. After editing passages, rebuild with `python -m investigator embed-knowledge`, recalibrate (below) and rerun `init-knowledge`. See [ADR 0008](docs/adr/0008-knowledge-bundle-and-visible-degradation.md) for every result status.

**Measure and calibrate retrieval.** [`data/knowledge/evaluation/queries.json`](data/knowledge/evaluation/queries.json) holds 36 exact, paraphrased and unrelated questions: 24 for tuning and 12 held out. With the bundle loaded:

```powershell
.\.venv\Scripts\python.exe -m investigator evaluate-knowledge --report data\knowledge\evaluation\report.md
```

The command prints how many cases keyword-only, semantic-only and hybrid search pass on each split. Semantic and hybrid rows need embeddings and a key. With `--calibrate --write`, it chooses the keyword minimum (distinct query terms a passage must share) and the cosine cutoff together on the tuning split only, stores them in the manifest and marks them calibrated. That changes the corpus fingerprint, so rerun `init-knowledge` afterwards. The [latest report](data/knowledge/evaluation/report.md) is committed with the bundle.

### Prepare assessments

The app shows a saved batch of assessments; opening or browsing a case never calls the model.

**Generate a batch** (needs `OPENAI_API_KEY` and `OPENAI_MODEL`; set `DATABASE_URL` to a loaded knowledge base so guidance is retrieved first):

```powershell
.\.venv\Scripts\python.exe -m investigator assess --export
```

For each case, `assess` works in this order:
1. Retrieves public guidance using generic terms.
2. Asks the model for a structured draft. The case evidence and the guidance go in as separate inputs; the rule baseline's risk band is never included.
3. Checks the draft in code, retrying once.
4. If the draft still fails, saves a labeled **rules-only fallback** with the reason. Fallbacks are counted separately.
5. Saves the batch to SQLite.

`--export` also writes the replay to `data/assessments/replay.json`. Without a key, the command prints `Blocked` and changes nothing. Use `--cases C1050 C1037` to try a few cases, `--no-guidance` to skip retrieval, and `--concurrency` to limit parallel model calls (default 4).

**Open the replay without a key:**

```powershell
.\.venv\Scripts\python.exe -m investigator load-replay
```

Loading checks that the replay has one draft per case, was made from the current referral file, prompt, draft schema, playbook and knowledge corpus, and that every citation resolves. Otherwise it refuses and says how to regenerate. If the referral file changes after a batch is loaded, the queue reports `assessments_not_ready` (`stale_batch`) instead of showing drafts made from different data. The replay is committed at `data/assessments/replay.json`; the assignment states the CSV is synthetic, so both are published.

**Grade against the golden cases.** [`data/evaluation/golden_cases.json`](data/evaluation/golden_cases.json) writes down the expected *ranges* for the design plan's worked cases (C1001, C1015, C1022, C1024, C1031, C1037, C1042, C1050):

```powershell
.\.venv\Scripts\python.exe -m investigator evaluate-assessments
.\.venv\Scripts\python.exe -m investigator evaluate-assessments --compare-guidance
```

- **First command:** grades the loaded batch with no model call.
- **Second command:** reruns the golden cases with and without retrieved guidance, holding the model, prompt and evidence constant. It needs a key.
- **What the grading covers:** code checks the risk range, which signals drive or are discounted, the hypotheses, whether the next check names a record, and prohibited claims. Reading the drafts is still needed to judge reasoning.

### Ask a case and reassess

Both need `OPENAI_API_KEY` and `OPENAI_MODEL`. Set `DATABASE_URL` to a loaded knowledge base if replies should be able to search public guidance. Without a key, the saved thread stays readable.

| Route | What it does |
|---|---|
| `GET /api/cases/{case}/chat` | The case's thread, including version markers |
| `POST /api/cases/{case}/chat` | Asks about the assessment on screen, with optional uploaded document IDs |
| `POST /api/cases/{case}/reassessments` | Makes a fresh AI assessment as the next version |

- **What a reply does:** it explains that exact saved version. It may read this case's evidence, documents, sources, playbook checks and public guidance through read-only tools, and it cites what it used.
- **Failures:** a reply that cites another case, cites something it did not read, or states a prohibited conclusion is rejected. The API then returns a retryable error and saves nothing.
- **Reassessment:** it reads the case's uploaded pages as investigator-supplied evidence and saves version n+1, adding a `v1 -> v2` marker to the thread. It returns `409 stale_assessment` if the screen is out of date. Earlier versions and review status never change.

**Demo documents** for the walkthrough are SYNTHETIC PDFs built from the referral file's claim numbers, committed in `data/demo/`. To regenerate them:

```powershell
.\.venv\Scripts\python.exe -m investigator demo-documents
```

Upload `C1050-corrected-invoice.pdf` to C1050, ask whether it changes the duplicate-billing concern, then reassess. In a live check with `gpt-5.4-mini`, the reply cited the invoice page and reassessment moved C1050 from moderate to low. A later question about v1 still explained v1.

### Read the event log

The backend and the CLI write one JSON line per event to stderr. Set `INVESTIGATOR_LOG_FILE` to keep the same lines in a file. Each line has an `event` name, the `request_id` when it came from an HTTP request, and IDs, labels, counts and timings, never note, chat or document text.

| Event | Written when | Answers |
|---|---|---|
| `assessment.case_completed` | Batch triage finishes a case | AI draft or rules-only fallback, risk, triage call, rule baseline and whether they agree, lane, holds, guidance used, attempts and time |
| `assessment.attempt_failed` | A model call fails or a draft fails the checks | Which check or error, and whether it was retried |
| `assessment.batch_completed` | `assess` finishes | Draft and fallback counts, AI-rules disagreements, total time |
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

### Configuration

Set these in the backend's shell. Never put secrets in the frontend or in Git. Keep this table sorted by variable name.

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | unset | PostgreSQL with pgvector for public knowledge. Needed by `init-knowledge`, `search-knowledge`, and by `assess`, chat and reassessment to retrieve guidance. Never printed or logged. |
| `INVESTIGATOR_DOCUMENTS_DIR` | `.local/documents` | Where uploaded originals are stored. Must not be inside the built UI folder. |
| `INVESTIGATOR_FRONTEND_DIST` | `frontend/dist` | Built UI served by FastAPI. Skipped if there is no build. |
| `INVESTIGATOR_LOG_FILE` | unset | Also write the JSON event log to this file, one event per line. Read by the app and the CLI. |
| `INVESTIGATOR_LOG_LEVEL` | `INFO` | Log level for the JSON application logs. |
| `INVESTIGATOR_REFERRALS_CSV` | `data/sample_cases.csv` | Referral file read by the `baseline`, `assess` and `load-replay` commands and by the case routes. |
| `INVESTIGATOR_SQLITE_PATH` | `.local/investigator.sqlite3` | Local investigation state. Created on startup. |
| `OPENAI_API_KEY` | unset | Enables live AI together with `OPENAI_MODEL`, embeds knowledge search queries, and lets `embed-knowledge` build bundle embeddings. Never returned by the API or logged. |
| `OPENAI_MODEL` | unset | Model for `assess`, `evaluate-assessments --compare-guidance`, case chat and reassessment. |

Browsing a loaded batch, citations, the saved chat thread and human review need no key. Generating assessments, asking new questions and reassessment do.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
npm --prefix .\frontend test
```

Backend tests use temporary databases and never call a model; tests that need PostgreSQL, the supplied CSV or a live model skip with a reason unless configured. To run the knowledge integration tests, set `INVESTIGATOR_TEST_DATABASE_URL` to a disposable pgvector database and run `pytest -m postgres`; each test creates and drops its own schema. The full set of checks a PR must pass is in [CONTRIBUTING.md](CONTRIBUTING.md#checks).

## Documentation

| Document | Read it for |
|---|---|
| [Design plan](docs/design-plan.md) | The investigator problem, product scope, AI reasoning approach and evaluation plan |
| [Architecture](docs/architecture.md) | System context, layers and dependency rules, repository map, data stores, contract flow and extension points |
| [Decision records](docs/adr/README.md) | Why the stack, storage split, contract-first API and toolchain pins were chosen |
| [Contributing](CONTRIBUTING.md) | Branch workflow, Definition of Done, required checks and coding conventions |
| [Write-up (3 slides)](docs/writeup/junior-ai-investigator.pptx) | The product, architecture, trade-offs and how the investigator stays in control |
| [PR handoffs](docs/copilot-pr-handoffs.md) | The seven roadmap PRs (PR #7 combines conversation and the reviewer release), their dependencies and copy-ready agent prompts |
