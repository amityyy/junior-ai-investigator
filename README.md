# Junior AI Investigator

A local prototype that prepares flagged long-term care referrals for an insurance fraud investigator. The AI drafts an assessment for each case. The investigator reviews the evidence, challenges the AI and decides what happens next. See the [design plan](docs/design-plan.md) and the [PR roadmap and Copilot handoffs](docs/copilot-pr-handoffs.md).

> **Status: PR #1 foundation.** The React frontend and FastAPI backend run together, share a versioned API contract and report runtime status. No referrals, assessments, knowledge base or chat exist yet; those arrive in PRs #2 to #7. Until then, `/api/queue` and `/api/cases/{id}` return a documented `assessments_not_ready` error rather than placeholder data.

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

### Configuration

Set these in the backend's shell. Never put secrets in the frontend or in Git. Keep this table sorted by variable name.

| Variable | Default | Purpose |
|---|---|---|
| `INVESTIGATOR_FRONTEND_DIST` | `frontend/dist` | Built UI served by FastAPI. Skipped if there is no build. |
| `INVESTIGATOR_LOG_LEVEL` | `INFO` | Log level for the JSON application logs. |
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
