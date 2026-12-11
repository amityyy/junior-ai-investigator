# Junior AI Investigator

A local prototype that prepares flagged long-term care referrals for an insurance fraud investigator. Before anyone opens a case, the AI drafts an assessment with evidence and citations. The investigator then reviews that evidence, questions the AI and decides what happens next.

- **Morning briefing and queue:** the 50 supplied referrals, sorted into lanes, with an AI call, risk, claim amount and each case's screening signals side by side. The [evaluation](data/evaluation/report.md) covers 50 code-checked AI drafts from `gpt-5.4-mini-2026-03-17`, 11 golden cases, a three-run consistency check and counterfactual changes to real cases.
- **Case workspace:**
  - How the AI combined the signals into concern threads, and each signal's value, where it sits among cases of the same care setting and how the AI used it, with every claim cited to the case data.
  - Safety holds, and what was checked in code and what nobody has checked yet.
- **Signal guide:** before assessing any case, the AI reads facts about the queue and decides which signals matter, which overlap and what innocently explains each. Code checks it, every case reads it, and investigators can add notes for the next one. No fixed cutoffs are involved ([ADR 0012](docs/adr/0012-ai-signal-guide-and-concern-threads.md)).
- **Human in control:**
  - Accept or reject each finding, add notes and record a decision.
  - Ask the case questions, attach documents and reassess. These three need an OpenAI key.

The [write-up](docs/writeup/junior-ai-investigator.pptx) (a cover and 3 slides, with speaker notes; [previews](docs/writeup/preview/)) covers the product, architecture, trade-offs and human-in-the-loop design.

## Key decisions

| Decision | Why | Left out |
|---|---|---|
| **The AI decides which signals matter.** It writes a signal guide from facts code computes about the queue, then groups each case's signals into concern threads; the strongest thread sets the risk. | The signals are illustrative and have no outcomes, so any fixed cutoff would be our own guess. The guide makes the weighting visible, checkable and open to investigator notes. | Fixed cutoffs and weights. A simple checklist exists only as the labeled fallback and an evaluation baseline; the AI never sees it. |
| **Code supplies facts and checks every output.** Citations are enums of the case's own evidence; numbers, peer direction, wording and the risk-follows-threads rule are validated; one retry lists the failures, then a labeled fallback. | An investigator must be able to trust that every claim points at real case data. | Free-text answers that cannot be checked. |
| **Safety limits never depend on the AI.** A shared claim number or missing input blocks closing; a Low call with a duplicate or overlap flag cannot reach Quick review. | The riskiest mistake is quietly closing a real case. | Letting the AI close cases. The investigator records every decision. |
| **Precomputed batch with a no-key replay.** | Opening a case is instant and free, and every reviewer sees the same drafts. | Calling the model when a case opens. |
| **One structured call per case, not agents.** | Easier to validate, evaluate and explain. | Multi-agent orchestration. |
| **Uncertainty shown, not hidden.** Confidence is about the triage call, never a probability of fraud; unconnected sources read "unknown, not clean"; missing values are never read as 0. | Missing information is not evidence either way. | Payment, policy and history connectors (shown as not connected). |

Known limit: each hypothesis's for/against citations are kept in the data but not shown, because a two-way split pushed context such as a recent policy change into "against". The next step is a richer evidence schema (supporting, counterevidence, compatible context, unresolved), which needs the 50 drafts regenerated.

## Quick start

You need **Python 3.11+** and **Node.js 22.12+, 24 or 26** (with npm). No API key, Docker or database is needed.

```bash
git clone https://github.com/amityyy/junior-ai-investigator.git
cd junior-ai-investigator
python scripts/start.py        # Windows: py scripts\start.py   macOS/Linux: python3 scripts/start.py
```

The script does everything and opens <http://127.0.0.1:8000> in your browser:

1. Creates `.venv` and installs the Python packages.
2. Installs and builds the web UI.
3. Loads the 50 saved AI assessments (`data/assessments/replay.json`).
4. Starts the server and prints `READY http://127.0.0.1:8000`.

The first run takes a few minutes; later runs skip finished steps and start in seconds. Press **Ctrl+C** to stop. Your verdicts, notes and uploads are kept between runs in `.local/`.

To start over from the saved assessments, run `python scripts/start.py --reset-demo`; it deletes local verdicts, notes and uploads.

| Option | Effect |
|---|---|
| `--set-key` | Save an OpenAI key to `.env` with a hidden prompt (see below), then exit |
| `--no-key` | Start with live AI off, even if a key is saved |
| `--port 8010` | Use another port. By default the script takes the first free port from 8000 |
| `--no-browser` | Do not open a browser tab |
| `--reset-demo` | Delete local verdicts, notes, uploads and reassessments, then reload the saved assessments |
| `--setup-only` | Install, build and load data, then exit |

## Turn on live AI (optional)

Case chat and reassessment call OpenAI with **your** key. Store it once:

```bash
python scripts/start.py --set-key
```

1. It asks for the key with hidden input and offers `gpt-5.4-mini-2026-03-17` as the model.
2. It checks the key with OpenAI.
3. It saves the key to `.env`, which is git-ignored.

Then run `python scripts/start.py` again. The start-up output shows `Live AI: on (gpt-5.4-mini-2026-03-17)`.

**Other ways to set the key:**
- Copy [`.env.example`](.env.example) to `.env` and fill it in.
- Set `OPENAI_API_KEY` (and optionally `OPENAI_MODEL`) in your shell. Shell variables take priority over `.env`.

**Where the key goes:**
- Only the local backend process reads it.
- The script never prints it.
- The API and the browser never receive it.
- The event log never records it.

If the key is rejected, the app still starts, with live AI off, and tells you why.

## Run it with an AI coding agent

Give this repository to your coding agent (GitHub Copilot, Cursor, Claude Code, Codex and others) and ask it to *"run this prototype for me"*. [AGENTS.md](AGENTS.md) tells the agent what to do:

1. Check Python and Node.js.
2. Ask whether you want live AI.
3. **Ask you to run `--set-key` in your own terminal.** The agent never asks for the key in chat and never reads `.env`.
4. Start the app and give you the URL.

## Five-minute walkthrough

1. **Morning briefing.** See the AI's calls by lane, the calls to read before trusting them, and the data to check, such as the claim number shared by C1001 and C1031. Each count opens the filtered queue. Open **Signal guide** to see how the AI decided which signals matter for this queue.
2. **Open C1050** from the queue. On **Overview**, read **Why the AI flagged this** (a duplicate and overlap that a correction could explain), open **All signals** to see where each value sits among similar cases and the AI's reason, and click a citation: `E` is a supplied value, `K` (on **Reasoning**) is public guidance. **Trust and limits** says how far to rely on the call and what nobody has checked yet; what code checked is folded below it.
3. **Review it.** Accept or reject a finding (rejecting needs a reason), add a note, then choose **Record decision**.
4. **Try a safety limit.** Open C1001 and try to close it as **No further SIU work**. The app refuses because the claim number is shared with another case.
5. **With live AI:**
   - In **Ask this case**, ask "Why this risk, and were payments checked?".
   - Attach `data/demo/C1050-corrected-invoice.pdf` (SYNTHETIC) and ask whether it changes the duplicate-billing concern.
   - Choose **↻ Reassess**. Overview shows what changed since v1.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `Cannot start: Python 3.11+ is needed` or `Node.js ... is not supported` | Install a supported version from [python.org](https://www.python.org/downloads/) or [nodejs.org](https://nodejs.org/), open a new terminal and rerun |
| `python` opens the Microsoft Store on Windows | Use `py scripts\start.py` |
| `Port 8000 is in use; using 8001` | Nothing to fix: open the URL on the `READY` line |
| `Live AI off: ... rejected the key (401)` or `cannot use model` | Run `python scripts/start.py --set-key` with a valid key, or a model your key can use |
| A chat reply fails with a retryable error | The model's reply failed a safety check or the call failed; nothing was saved. Ask again |
| You want a clean demo again | `python scripts/start.py --reset-demo` |

## Run manually

The script is a shortcut for these steps. From the repository root in PowerShell (on macOS or Linux, use `python3 -m venv .venv` and `.venv/bin/python`):

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm --prefix .\frontend ci
npm --prefix .\frontend run build
.\.venv\Scripts\python.exe -m investigator load-replay
.\.venv\Scripts\python.exe -m uvicorn investigator.api:app --host 127.0.0.1 --port 8000 --no-access-log
```

FastAPI serves both the built UI and `/api` from one process. The interactive API docs are at <http://127.0.0.1:8000/api/docs>. Set `OPENAI_API_KEY` and `OPENAI_MODEL` in the same shell before starting uvicorn to turn on live AI. Running `load-replay` again replaces the loaded batch and its reassessed versions.

**Optional: public-guidance search.** For chat and reassessment to search public guidance, start PostgreSQL with pgvector, load the bundle and set `DATABASE_URL`. See the [reference](docs/reference.md#public-knowledge-base). Without it, replies say guidance is not connected.

The [feature and command reference](docs/reference.md) covers the rest:
- Development mode with Vite.
- The counting rule (fallback and evaluation baseline) and document uploads.
- Every review feature, the knowledge base, generating and grading assessments.
- Chat and reassessment routes, and the event log.

## Configuration

Set these in the backend's shell or in `.env` (read by `scripts/start.py`; shell values win). Never put secrets in the frontend or in Git. Keep this table sorted by variable name.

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
| `OPENAI_MODEL` | unset | Model for `assess`, `evaluate-assessments --compare-guidance` and `--runs`, case chat and reassessment. |

Browsing a loaded batch, citations, the saved chat thread and human review need no key. Generating assessments, asking new questions and reassessment do.

## Tests

Install the test and lint tools once, then run both suites:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest
npm --prefix .\frontend test
```

The tests cover the product's guarantees (input validation, signal facts, the signal guide checks, the counting rule and safety holds, draft checks with retry and fallback, citations, chat, human review, the event log and the launcher). They use temporary databases and fake models, so they never need PostgreSQL, a key or the network. The checks on the supplied 50-case CSV skip with a reason if the file is missing. The full set of checks a PR must pass is in [CONTRIBUTING.md](CONTRIBUTING.md#checks).

## Documentation

| Document | Read it for |
|---|---|
| [Feature and command reference](docs/reference.md) | Every command, review feature, the knowledge base, generating and grading assessments, chat routes and the event log |
| [AGENTS.md](AGENTS.md) | How a coding agent runs the prototype and handles the API key |
| [Design plan](docs/design-plan.md) | The investigator problem, product scope, AI reasoning approach and evaluation plan |
| [Architecture](docs/architecture.md) | System context, layers and dependency rules, repository map, data stores, contract flow and extension points |
| [Decision records](docs/adr/README.md) | Why the stack, storage split, contract-first API, checked AI batch, signal guide and review records were chosen |
| [Contributing](CONTRIBUTING.md) | Branch workflow, Definition of Done, required checks and coding conventions |
| [Write-up (cover + 3 slides)](docs/writeup/junior-ai-investigator.pptx) | The product, architecture, trade-offs and how the investigator stays in control |
