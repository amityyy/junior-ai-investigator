# Junior AI Investigator

A local prototype that prepares flagged long-term care referrals for an insurance fraud investigator. The AI drafts an assessment for each case. The investigator reviews the evidence, challenges the AI and decides what happens next. See the [design plan](docs/design-plan.md) and the [PR roadmap and Copilot handoffs](docs/copilot-pr-handoffs.md).

> **Status: PR #2 case evidence, PR #3 public knowledge, PR #4 document uploads and the first part of PR #6 human review.** The React frontend and FastAPI backend run together, share a versioned API contract and report runtime status. The backend validates the referral file, cites every supplied field and computes the rule baseline, safety holds and baseline lanes. The public-guidance knowledge base can be loaded into PostgreSQL and searched from the command line; it is not yet wired into assessments or the UI. Investigators can upload documents to a case and open each page by its `D` citation. The investigator workspace (morning briefing, queue, case page, Quick review and review forms) and the human review API are in place; they fill in once an assessment batch is loaded. Assessments and chat arrive in PRs #5 and #7; until PR #5 serves the queue, `/api/queue` and `/api/cases/{id}` return a documented `assessments_not_ready` error rather than placeholder data.

## Prerequisites

- Python 3.11 or newer (tested with 3.12)
- Node.js 22.12+, 24 or 26 (tested with 26.13) and npm
- No API key or Docker is needed. PostgreSQL with pgvector is needed only for the [public knowledge base](#public-knowledge-base); the app starts without it.

## Run it

From the repository root in PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
npm --prefix .\frontend ci
npm --prefix .\frontend run build
.\.venv\Scripts\python.exe -m uvicorn investigator.api:app --host 127.0.0.1 --port 8000 --no-access-log
```

Open <http://127.0.0.1:8000>. FastAPI serves both the built React app and `/api`, so a reviewer starts one process. The page should show **Connected**, **No assessments loaded** and **Live AI off**. Interactive API docs are at <http://127.0.0.1:8000/api/docs>.

Use `requirements.txt` instead of `requirements-dev.txt` to run the app without the test and lint tools. On macOS or Linux, use `python3 -m venv .venv` and `.venv/bin/python`.

### Development mode

Run the backend as above, then start Vite in a second terminal:

```powershell
npm --prefix .\frontend run dev
```

Open <http://127.0.0.1:5173>. Vite reloads the UI on save and forwards `/api` to `http://127.0.0.1:8000`; set `INVESTIGATOR_API_ORIGIN` to point it elsewhere. Add `--reload` to the uvicorn command to restart the backend on Python changes.

### Check the referral file and rule baseline

The supplied 50-case file is not in Git. Copy it to `data/sample_cases.csv`, or set `INVESTIGATOR_REFERRALS_CSV`, then run:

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

Open <http://127.0.0.1:8000>. Until an assessment batch is loaded (roadmap PR #5), the workspace says **No assessments loaded yet** instead of showing placeholder cases.

- **Morning briefing:** computed from the prepared queue with no model call. It shows the AI's calls, lane counts, AI-vs-rules disagreements, data to check (such as a repeated claim number), queue patterns and review progress. Every count links to the filtered queue.
- **Queue:** every lane, including Quick review, plus an **AI vs. rules** filter. Each row shows the call, risk and confidence, the summary and first step, holds and review status.
- **Case page:** the call with the assessment ID on screen, safety holds, case evidence and source availability. Citations open beside the case: `E` the supplied value, `D` an uploaded page (labeled as investigator-supplied), `N` a note. The **Ask this case** slot is ready for case conversation (PR #7).
- **Review:**
  - Notes are saved with a timestamp and never change the status.
  - A decision is **Awaiting evidence**, **Escalated for review** or **No further SIU work**, always with a reason, and closing needs confirmation.
  - Every decision names the assessment on screen. If that assessment is no longer current, the save returns `409 stale_assessment` and nothing changes.
  - Closing a case with a shared claim number or an input to check returns `409 review_blocked`, on screen and on the server.
- **Quick review:** one eligible case at a time. Confirm the closure, move the case to Verify next with a reason, or skip it. Every 10th Quick review closure is marked **Second look**.
- **Records request:** a template filled from the case. Edit it, save versions, download it as Markdown. Nothing is sent from the app.

Decisions, notes and drafts are stored in `INVESTIGATOR_SQLITE_PATH` and survive a restart. The endpoints are `GET /api/cases/{id}/review`, `POST .../notes`, `.../disposition`, `.../lane-override`, and `GET`/`POST .../records-request`. See [ADR 0009](docs/adr/0009-human-review-records-and-save-time-safety.md).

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

### Configuration

Set these in the backend's shell. Never put secrets in the frontend or in Git. Keep this table sorted by variable name.

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | unset | PostgreSQL with pgvector for public knowledge. Needed by `init-knowledge` and `search-knowledge`. Never printed or logged. |
| `INVESTIGATOR_DOCUMENTS_DIR` | `.local/documents` | Where uploaded originals are stored. Must not be inside the built UI folder. |
| `INVESTIGATOR_FRONTEND_DIST` | `frontend/dist` | Built UI served by FastAPI. Skipped if there is no build. |
| `INVESTIGATOR_LOG_LEVEL` | `INFO` | Log level for the JSON application logs. |
| `INVESTIGATOR_REFERRALS_CSV` | `data/sample_cases.csv` | Referral file read by `python -m investigator baseline` and the case document routes. Not committed. |
| `INVESTIGATOR_SQLITE_PATH` | `.local/investigator.sqlite3` | Local investigation state. Created on startup. |
| `OPENAI_API_KEY` | unset | Enables live AI together with `OPENAI_MODEL`, embeds knowledge search queries, and lets `embed-knowledge` build bundle embeddings. Never returned by the API or logged. |
| `OPENAI_MODEL` | unset | Model for chat and reassessment. |

Saved assessments and human review will not need a key. Live chat and reassessment will.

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
| [PR handoffs](docs/copilot-pr-handoffs.md) | The eight roadmap PRs, their dependencies and copy-ready agent prompts |
