-- Saved assessment batches and their versioned assessments. A loaded batch is the queue's source.
-- Versions start at 1 per case within a batch; PR #7 adds reassessments as later versions.
CREATE TABLE assessment_batches (
    batch_id             TEXT PRIMARY KEY,
    provenance           TEXT NOT NULL CHECK (provenance IN ('replay', 'generated', 'fixture')),
    referral_fingerprint TEXT NOT NULL,
    info_json            TEXT NOT NULL,
    loaded_at            TEXT NOT NULL
);

CREATE TABLE assessments (
    batch_id      TEXT    NOT NULL REFERENCES assessment_batches (batch_id) ON DELETE CASCADE,
    case_id       TEXT    NOT NULL,
    version       INTEGER NOT NULL CHECK (version >= 1),
    assessment_id TEXT    NOT NULL,
    kind          TEXT    NOT NULL CHECK (kind IN ('ai_draft', 'rules_only_fallback')),
    digest        TEXT    NOT NULL,
    record_json   TEXT    NOT NULL,
    PRIMARY KEY (batch_id, case_id, version),
    UNIQUE (batch_id, assessment_id)
);
