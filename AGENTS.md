# Instructions for AI coding agents

This file tells a coding agent (GitHub Copilot, Codex, Cursor, Claude Code and others) how to run this prototype for a user. To change the code instead, follow [CONTRIBUTING.md](CONTRIBUTING.md).

## Run the prototype for a user

Goal: the user's browser shows the app at `http://127.0.0.1:8000`, with live AI on if they want it.

1. **Check prerequisites.** Run `python --version` (on Windows, `py --version` also works) and `node --version`.
   - Python must be 3.11+.
   - Node.js must be 22.12+, 24 or 26, with npm.
   - If either is missing or too old, tell the user what to install (https://www.python.org/downloads/, https://nodejs.org/). Do not install system software without asking.
   - Docker, PostgreSQL and an API key are optional.
2. **Ask one question:** do they want live AI (case chat and reassessment)? It needs their own OpenAI API key. Without one, the queue, the 50 saved AI assessments, citations and all review actions still work.
3. **If they want live AI, have the user store the key themselves.** Tell them to run this in their own terminal, in the repository folder:

   ```
   python scripts/start.py --set-key
   ```

   It prompts with hidden input, checks the key with OpenAI and saves it to `.env`, which is git-ignored. If that is inconvenient, they can copy `.env.example` to `.env` and fill in `OPENAI_API_KEY` in an editor. Wait until they say it is done.
4. **Start the app.** Run this from the repository root as a long-running background process:

   ```
   python scripts/start.py
   ```

   - The first run installs packages and builds the UI, which takes a few minutes. Later runs take seconds.
   - Wait for the line `READY http://127.0.0.1:<port>`. The script picks the next free port if 8000 is busy, and opens the browser itself (`--no-browser` turns that off).
   - The line before it reports `Live AI: on (...)` or `Live AI: off (...)`. If a key was given but it says off, the earlier `Live AI off: ...` line explains why (for example, the key was rejected). Ask the user to rerun `--set-key`.
5. **Confirm and hand over.**
   - `GET http://127.0.0.1:<port>/api/health` returns `{"status":"ok"}`. `GET /api/runtime` shows `live_ai.enabled`.
   - Give the user the URL and suggest the five-minute walkthrough in [README.md](README.md#five-minute-walkthrough).
   - Leave the process running. Stopping it (Ctrl+C or ending the process) stops the app.

## Rules for the API key

- **Never ask the user to paste an API key into the chat.** Chat transcripts are stored and may be shared. Always use step 3.
- Never read, print, `cat`, `type`, `Get-Content`, grep or summarize `.env`. Never echo `OPENAI_API_KEY` or put it in a command line, a file other than `.env`, a commit or a log.
- If the user pastes a key into the chat anyway, do not use or repeat it. Tell them to revoke it at https://platform.openai.com/api-keys and use step 3 with a new key.
- `scripts/start.py` passes the key only to the local backend process and never prints it. The browser and the API never receive it.

## Other commands

| Need | Command |
|---|---|
| Start without live AI even if a key is saved | `python scripts/start.py --no-key` |
| Use another port | `python scripts/start.py --port 8010` |
| Set up only, then exit (a quick check) | `python scripts/start.py --setup-only` |
| Start over from the saved AI assessments (deletes local verdicts, notes, uploads and reassessments in `.local/`) | `python scripts/start.py --reset-demo`; ask the user first |
| Manual steps, configuration, tests | [README.md](README.md) and [docs/reference.md](docs/reference.md) |
