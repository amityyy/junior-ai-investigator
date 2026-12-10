-- Uploaded-document metadata and extracted page text. Originals live in the DocumentStore.
-- Document IDs are numbered per case, so every lookup is keyed by case ID as well.
CREATE TABLE case_documents (
    case_id                    TEXT    NOT NULL,
    document_id                TEXT    NOT NULL,
    -- The numeric part of document_id, so the next number is MAX + 1 per case.
    document_number            INTEGER NOT NULL CHECK (document_number > 0),
    source_id                  TEXT    NOT NULL,
    category                   TEXT    NOT NULL,
    title                      TEXT    NOT NULL,
    file_name                  TEXT    NOT NULL,
    media_type                 TEXT    NOT NULL,
    size_bytes                 INTEGER NOT NULL CHECK (size_bytes > 0),
    sha256                     TEXT    NOT NULL,
    page_count                 INTEGER NOT NULL CHECK (page_count BETWEEN 1 AND 20),
    -- NULL when no text was extracted, so "not checked" differs from "not mentioned".
    mentions_case_claim_number INTEGER CHECK (mentions_case_claim_number IN (0, 1)),
    warnings_json              TEXT    NOT NULL DEFAULT '[]',
    uploaded_by                TEXT    NOT NULL,
    uploaded_at                TEXT    NOT NULL,
    PRIMARY KEY (case_id, document_id),
    UNIQUE (case_id, document_number),
    -- The same file twice on one case is a duplicate; on another case it is a new record.
    UNIQUE (case_id, sha256)
);

CREATE TABLE case_document_pages (
    case_id     TEXT    NOT NULL,
    document_id TEXT    NOT NULL,
    page_number INTEGER NOT NULL CHECK (page_number BETWEEN 1 AND 20),
    -- NULL for a page with no text (scan or image), never an empty string.
    page_text   TEXT,
    char_count  INTEGER NOT NULL CHECK (char_count >= 0),
    truncated   INTEGER NOT NULL DEFAULT 0 CHECK (truncated IN (0, 1)),
    PRIMARY KEY (case_id, document_id, page_number),
    FOREIGN KEY (case_id, document_id)
        REFERENCES case_documents (case_id, document_id) ON DELETE CASCADE
);
