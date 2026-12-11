-- The AI-written signal guide each assessment batch read, and investigators' notes on a guide.
-- A guide is replaced with its batch. Notes are append-only and outlive batches: the next guide
-- reads them before it is written.
CREATE TABLE signal_guides (
    batch_id   TEXT PRIMARY KEY REFERENCES assessment_batches (batch_id) ON DELETE CASCADE,
    guide_id   TEXT NOT NULL,
    guide_json TEXT NOT NULL
);

CREATE TABLE signal_guide_notes (
    note_number INTEGER PRIMARY KEY CHECK (note_number > 0),
    guide_id    TEXT    NOT NULL,
    signal      TEXT,
    body        TEXT    NOT NULL,
    author      TEXT    NOT NULL,
    created_at  TEXT    NOT NULL
);

CREATE TRIGGER signal_guide_notes_append_only BEFORE UPDATE ON signal_guide_notes
BEGIN SELECT RAISE(ABORT, 'signal guide notes are append-only'); END;
CREATE TRIGGER signal_guide_notes_no_delete BEFORE DELETE ON signal_guide_notes
BEGIN SELECT RAISE(ABORT, 'signal guide notes are append-only'); END;
