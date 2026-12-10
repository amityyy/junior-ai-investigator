-- One conversation per case: investigator questions, checked replies and version markers.
-- Each row stores the full validated ChatMessage; numbering is per case and never reused.
CREATE TABLE chat_messages (
    case_id        TEXT    NOT NULL,
    message_number INTEGER NOT NULL CHECK (message_number > 0),
    role           TEXT    NOT NULL CHECK (role IN ('investigator', 'assistant', 'marker')),
    body_json      TEXT    NOT NULL,
    created_at     TEXT    NOT NULL,
    PRIMARY KEY (case_id, message_number)
);
