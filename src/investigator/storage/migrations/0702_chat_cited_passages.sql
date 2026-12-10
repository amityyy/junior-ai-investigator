-- Keep the exact public passages cited in a chat reply, even if retrieval is later unavailable.
CREATE TABLE chat_cited_passages (
    case_id        TEXT    NOT NULL,
    message_number INTEGER NOT NULL,
    citation_id    TEXT    NOT NULL,
    passage_json   TEXT    NOT NULL,
    PRIMARY KEY (case_id, message_number, citation_id),
    FOREIGN KEY (case_id, message_number)
        REFERENCES chat_messages (case_id, message_number) ON DELETE CASCADE
);
