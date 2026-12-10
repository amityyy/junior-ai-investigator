# Junior AI Investigator

A local prototype that prepares flagged long-term care referrals for an insurance fraud investigator. The AI drafts an assessment for each case. The investigator reviews the evidence, challenges the AI and decides what happens next. See the [design plan](docs/design-plan.md) and the [PR roadmap and Copilot handoffs](docs/copilot-pr-handoffs.md).

> **Status: PR #2 case evidence and rule baseline.** The React frontend and FastAPI backend run together, share a versioned API contract and report runtime status. The backend can now validate the referral file, cite every supplied field and compute the rule baseline, safety holds and baseline lanes from the command line. Assessments, the knowledge base and chat arrive in PRs #3 to #7; until PR #5 serves the queue, `/api/queue` and `/api/cases/{id}` return a documented `assessments_not_ready` error rather than placeholder data.

## Prerequisites

- Python 3.11 or newer (tested with 3.12)
- Node.js 22.12+, 24 or 26 (tested with 26.13) and npm
- No API key, PostgreSQL or Docker is needed for this stage.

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

### Configuration

Set these in the backend's shell. Never put secrets in the frontend or in Git. Keep this table sorted by variable name.

| Variable | Default | Purpose |
|---|---|---|
| `INVESTIGATOR_FRONTEND_DIST` | `frontend/dist` | Built UI served by FastAPI. Skipped if there is no build. |
| `INVESTIGATOR_LOG_LEVEL` | `INFO` | Log level for the JSON application logs. |
| `INVESTIGATOR_REFERRALS_CSV` | `data/sample_cases.csv` | Referral file read by `python -m investigator baseline`. Not committed. |
| `INVESTIGATOR_SQLITE_PATH` | `.local/investigator.sqlite3` | Local investigation state. Created on startup. |
| `OPENAI_API_KEY` | unset | Enables live AI together with `OPENAI_MODEL`. Never returned by the API or logged. |
| `OPENAI_MODEL` | unset | Model for chat and reassessment. |

Saved assessments and human review will not need a key. Live chat and reassessment will.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
npm --prefix .\frontend test
```

Backend tests use temporary databases and never call a model; tests that need PostgreSQL, the supplied CSV or a live model skip with a reason unless configured. The full set of checks a PR must pass is in [CONTRIBUTING.md](CONTRIBUTING.md#checks).

## Documentation

| Document | Read it for |
|---|---|
| [Design plan](docs/design-plan.md) | The investigator problem, product scope, AI reasoning approach and evaluation plan |
| [Architecture](docs/architecture.md) | System context, layers and dependency rules, repository map, data stores, contract flow and extension points |
| [Decision records](docs/adr/README.md) | Why the stack, storage split, contract-first API and toolchain pins were chosen |
| [Contributing](CONTRIBUTING.md) | Branch workflow, Definition of Done, required checks and coding conventions |
| [PR handoffs](docs/copilot-pr-handoffs.md) | The eight roadmap PRs, their dependencies and copy-ready agent prompts |
