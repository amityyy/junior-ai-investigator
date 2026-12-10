# 0010. Keep human review in append-only records and enforce safety limits at save time

- **Status:** Accepted
- **Date:** 2026-12-09
- **Roadmap PR:** #6

## Context

The investigator, not the AI, owns a case's status and the verdict on each AI finding. Three things must hold no matter which screen saves a decision:

- a decision must apply to the assessment the investigator actually saw, not a newer version;
- the safety limits (a shared claim number or a missing required input) must block "No further SIU work";
- the history of what was decided, and on which assessment, must not be rewritten.

The queue, case and assessment reads come from the batch that PR #5 prepares and saves, and that batch knows nothing about human decisions.

## Decision

- **Records.** Decisions, notes, Quick review lane moves and records-request versions (migration `0601`), and finding verdicts (migration `0602`), live in SQLite. Triggers block updates and deletes: a new decision or verdict adds a row, and the latest row counts. Each decision stores a snapshot of the AI's call (assessment ID, digest, kind, risk, triage call and first step), so a later assessment version cannot change what the decision was based on. A finding verdict keeps the finding's text, the assessment ID and digest, and the reason when rejecting; the review shows only verdicts on the current assessment, because finding IDs (`f1` to `f3`) are numbered per version.
- **Stale writes.** Finding verdicts, decisions, lane moves and records-request saves name `expected_assessment_id`. The service compares it with the current assessment inside the SQLite write lock. If they differ, the save returns `409 stale_assessment` with both IDs and nothing is written. Notes are not refused, because a note is a human report that stays valid across versions.
- **Safety limits at save time.** The review service reuses PR #2's `check_closure`. A blocked closure, or a Quick review action on a case outside Quick review, returns `409 review_blocked` with the reason and hold codes. The screen disables what the server will refuse, but the server decides. React only compares values the backend already returns; it never re-runs triage rules.
- **Status is human-owned.** `ReviewStatusOverlay` wraps whichever `AssessmentReader` the app uses. It sets each case's `review_status` from the latest saved decision, or `not_started`. A saved Quick review move sets the minimum lane to Verify next, without demoting Priority review. The overlay recounts the lanes. Holds and the current assessment come from the batch, not from a human edit.
- **Quick review.** A case is eligible only while the batch puts it in Quick review with no holds and no lane move. Quick review can only close a case, or move it to Verify next with a reason; it can never move a case back. Every 10th Quick review closure is marked **Second look**, a prototype assumption about sampling.
- **Records request.** Code fills one template from the case and its saved assessment: safety-limit checks first, the recommended checks, unconnected sources named as not connected, what each explanation's deciding record would show, only accepted findings, notes labeled as the investigator's report, and cited evidence. No model call is involved, so it works without a key. Until a version is saved, the template is rebuilt from the latest verdicts and notes; saving creates a new version, and nothing is sent from the app.

## Consequences

- PR #5's snapshot reader sits under the overlay without changes to review code or the case routes, and every screen shows the same human status.
- Reassessment (PR #7) makes earlier writes stale automatically: once a new version is current, a save naming the old one returns `409`. Its verdicts start empty, and the rejected findings and notes on earlier versions stay available for the reassessment input.
- The AI-drafted closure note, escalation memo and records request with model checks are not part of this decision; the records request here is the fixed template the design asks for when no model is available.
- Undoing a decision means saving a new one. If supervisors need to correct or annotate decisions, add a separate record type rather than editing rows.
