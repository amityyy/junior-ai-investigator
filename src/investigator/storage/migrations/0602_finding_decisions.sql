-- The investigator's accept/reject verdict on each AI finding, pinned to the assessment
-- version it was made on. Append-only: changing a verdict adds a row; the latest one counts.
CREATE TABLE case_finding_decisions (
    case_id           TEXT    NOT NULL,
    decision_number   INTEGER NOT NULL CHECK (decision_number > 0),
    finding_id        TEXT    NOT NULL,
    verdict           TEXT    NOT NULL CHECK (verdict IN ('accepted', 'rejected')),
    reason            TEXT,
    finding_text      TEXT    NOT NULL,
    assessment_id     TEXT    NOT NULL,
    assessment_digest TEXT    NOT NULL,
    decided_by        TEXT    NOT NULL,
    decided_at        TEXT    NOT NULL,
    PRIMARY KEY (case_id, decision_number),
    CHECK (verdict = 'accepted' OR reason IS NOT NULL)
);

CREATE TRIGGER case_finding_decisions_append_only BEFORE UPDATE ON case_finding_decisions
BEGIN SELECT RAISE(ABORT, 'finding decisions are append-only'); END;
CREATE TRIGGER case_finding_decisions_no_delete BEFORE DELETE ON case_finding_decisions
BEGIN SELECT RAISE(ABORT, 'finding decisions are append-only'); END;
