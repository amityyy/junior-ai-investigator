# 0001. Use React and FastAPI, served as one process for reviewers

- **Status:** Accepted
- **Date:** 2026-12-09
- **Roadmap PR:** #1

## Context

The prototype needs a responsive investigator workspace (queue, evidence panel, case conversation, review forms) and a Python backend for data validation, retrieval and model calls. A single-file Python UI such as Streamlit would be quicker to start but makes side-by-side panels, citation previews and stateful conversations awkward, and it does not show a typical enterprise split between a typed API and a client. Reviewers should still be able to start the app with one command.

## Decision

- React with TypeScript and Vite for the browser, and FastAPI with Pydantic for the HTTP API.
- In reviewer mode, FastAPI serves the built React assets and `/api` from one process. Client-side routes fall back to `index.html`; unknown `/api` paths stay JSON errors.
- In development, Vite serves the UI and forwards `/api` to FastAPI. The browser always calls same-origin `/api`, so no CORS configuration is needed.
- No Docker Compose. Each external dependency (PostgreSQL later) is documented as a prerequisite.

## Consequences

- Reviewers start one process; developers get live reload.
- The API is a real boundary: business rules stay in Python services, and the UI cannot reach databases or the model.
- Building the UI needs Node.js. Revisit if the reviewer setup becomes too heavy.
