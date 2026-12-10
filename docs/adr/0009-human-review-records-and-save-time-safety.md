# 0009. Keep human review in append-only records and enforce safety limits at save time

- **Status:** Accepted
- **Date:** 2026-12-09
- **Roadmap PR:** #6

## Context

The investigator, not the AI, owns a case's status. Three things must hold no matter which screen saves a decision:

- a decision must apply to the assessment the investigator actually saw, not a newer version;
- the safety limits (a shared claim number or a missing required input) must block "No further SIU work";
- the history of what was decided, and on which assessment, must not be rewritten.

The queue and case reads come from the assessment batch that PR #5 prepares, and that batch knows nothing about human decisions.

## Decision

- **Records.** Decisions, notes, Quick review lane moves and records-request versions live in SQLite (migration `0601`). Triggers make them append-only: a new decision adds a row, and the latest row is the case's status. Each decision stores a snapshot of the AI's call (assessment ID, digest, kind, risk, triage call and first step), so a later assessment version cannot change what the decision was based on.
- **Stale writes.** Decisions, lane moves and records-request saves name `expected_assessment_id`. If it is not the current assessment, the save returns `409 stale_assessment` with both IDs and nothing is written. Notes record the assessment on screen but are not refused, because a note is a human report that stays valid across versions.
- **Safety limits at save time.** The review service reuses PR #2's `check_closure`. A blocked closure, or a Quick review action on a case outside Quick review, returns `409 review_blocked` with the reason and hold codes. The screen disables what the server will refuse, but the server decides. React only compares values the backend already returns; it never re-runs triage rules.
- **Status is human-owned.** `ReviewStatusOverlay` wraps whichever `AssessmentReader` the app uses. It sets each case's `review_status` from the latest saved decision, or `not_started`, and applies lane moves. It recounts the lanes so the queue stays valid. The review service reads the raw batch underneath, so holds and the current assessment come from the batch, not from a human edit.
- **Quick review.** A case is eligible only while the batch puts it in Quick review with no holds and no lane move. Quick review can only close a case, or move it to Verify next with a reason; it can never move a case back. Every 10th Quick review closure is marked **Second look**, a prototype assumption about sampling.
- **Records request.** Code fills one template from the case: safety-limit checks first, unconnected sources named as not connected, cited evidence listed. No model call is involved, so it works without a key. Saving creates a new version; nothing is sent from the app.

## Consequences

- PR #5 can replace the assessment reader without touching review code or the case routes, and every screen shows the same human status.
- Finding-level accept/reject needs finding IDs from PR #5's assessment shape; it will reuse the same stale-write and append-only rules in a later migration in the `0600` range.
- Undoing a decision means saving a new one. If supervisors need to correct or annotate decisions, add a separate record type rather than editing rows.
