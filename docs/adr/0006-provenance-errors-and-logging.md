# 0006. Show provenance explicitly, use one error envelope, keep logs privacy-safe

- **Status:** Accepted
- **Date:** 2026-12-09
- **Roadmap PR:** #1

## Context

Investigators must be able to trust what they see. A screen must never pass hand-written fixtures or a rules-only fallback off as an AI assessment. Failures must be explainable and traceable without exposing chat text, notes or secrets.

## Decision

- Every assessment batch declares its provenance: `replay`, `generated` or `fixture`. Fixtures cannot name a model; a batch with AI drafts must. The UI labels each one differently.
- Live AI is reported separately with a reason when it is off, so saved work is clearly usable without a key.
- Every source read returns `available`, `empty`, `unavailable` or `error` with a reason code. An unconnected source is a normal result, not a failure.
- Every API error uses one envelope: stable `code`, user-facing `message`, `request_id`, `retryable`, field-level issues without the submitted value, and optional details.
- Each request gets an ID, echoed in `X-Request-ID` and in errors. One JSON log line per request records method, path, status and duration. Logs never include keys, chat text, notes or file contents.

## Consequences

- The UI can always say what the investigator is looking at and what to do next.
- Request IDs connect a user's report to the server log without exposing content.
- New features must use these shapes rather than inventing their own error or status formats.
