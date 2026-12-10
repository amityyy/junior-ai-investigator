-- Human review records: decisions, notes, lane overrides and records-request drafts.
-- The investigator owns them; the AI and chat never write here. Rows are append-only.
CREATE TABLE case_dispositions (
    case_id            TEXT    NOT NULL,
    disposition_number INTEGER NOT NULL CHECK (disposition_number > 0),
    status             TEXT    NOT NULL CHECK (status IN (
                           'awaiting_evidence', 'escalated_for_review', 'no_further_siu_work')),
    reason             TEXT    NOT NULL,
    source             TEXT    NOT NULL CHECK (source IN ('case_detail', 'quick_review')),
    second_look        INTEGER NOT NULL DEFAULT 0 CHECK (second_look IN (0, 1)),
    -- The AI's call as it stood when the investigator decided, so later versions cannot
    -- rewrite what the decision was based on.
    assessment_id      TEXT    NOT NULL,
    assessment_digest  TEXT    NOT NULL,
    assessment_kind    TEXT    NOT NULL,
    ai_risk_level      TEXT    NOT NULL,
    ai_triage_call     TEXT,
    ai_first_step      TEXT,
    decided_by         TEXT    NOT NULL,
    decided_at         TEXT    NOT NULL,
    PRIMARY KEY (case_id, disposition_number)
);

CREATE TABLE case_notes (
    case_id       TEXT    NOT NULL,
    note_number   INTEGER NOT NULL CHECK (note_number > 0),
    body          TEXT    NOT NULL,
    assessment_id TEXT    NOT NULL,
    author        TEXT    NOT NULL,
    created_at    TEXT    NOT NULL,
    PRIMARY KEY (case_id, note_number)
);

-- At most one per case: a human can move a Quick review case to Verify next, never back.
CREATE TABLE case_lane_overrides (
    case_id       TEXT PRIMARY KEY,
    from_lane     TEXT NOT NULL CHECK (from_lane = 'quick_review'),
    to_lane       TEXT NOT NULL CHECK (to_lane = 'verify_next'),
    reason        TEXT NOT NULL,
    assessment_id TEXT NOT NULL,
    decided_by    TEXT NOT NULL,
    decided_at    TEXT NOT NULL
);

CREATE TABLE case_records_requests (
    case_id       TEXT    NOT NULL,
    version       INTEGER NOT NULL CHECK (version > 0),
    body          TEXT    NOT NULL,
    assessment_id TEXT    NOT NULL,
    saved_by      TEXT    NOT NULL,
    saved_at      TEXT    NOT NULL,
    PRIMARY KEY (case_id, version)
);

-- Triggers enforce append-only in the database itself, so even writes from outside
-- the review service cannot rewrite history.
CREATE TRIGGER case_dispositions_append_only BEFORE UPDATE ON case_dispositions
BEGIN SELECT RAISE(ABORT, 'review decisions are append-only'); END;
CREATE TRIGGER case_dispositions_no_delete BEFORE DELETE ON case_dispositions
BEGIN SELECT RAISE(ABORT, 'review decisions are append-only'); END;
CREATE TRIGGER case_notes_append_only BEFORE UPDATE ON case_notes
BEGIN SELECT RAISE(ABORT, 'notes are append-only'); END;
CREATE TRIGGER case_notes_no_delete BEFORE DELETE ON case_notes
BEGIN SELECT RAISE(ABORT, 'notes are append-only'); END;
CREATE TRIGGER case_lane_overrides_append_only BEFORE UPDATE ON case_lane_overrides
BEGIN SELECT RAISE(ABORT, 'lane overrides are append-only'); END;
CREATE TRIGGER case_lane_overrides_no_delete BEFORE DELETE ON case_lane_overrides
BEGIN SELECT RAISE(ABORT, 'lane overrides are append-only'); END;
CREATE TRIGGER case_records_requests_append_only BEFORE UPDATE ON case_records_requests
BEGIN SELECT RAISE(ABORT, 'saved drafts are versioned, not edited'); END;
CREATE TRIGGER case_records_requests_no_delete BEFORE DELETE ON case_records_requests
BEGIN SELECT RAISE(ABORT, 'saved drafts are versioned, not edited'); END;
