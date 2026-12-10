"""One conversation per case in local SQLite. Messages are appended, never edited."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from contextlib import closing
from pathlib import Path

from investigator.contracts.conversation import ChatMessage
from investigator.contracts.knowledge import KnowledgePassage
from investigator.storage.sqlite import connect


class ChatStore:
    def __init__(self, sqlite_path: Path) -> None:
        self._path = sqlite_path

    def messages(self, case_id: str) -> list[ChatMessage]:
        with closing(connect(self._path)) as conn:
            rows = conn.execute(
                "SELECT body_json FROM chat_messages WHERE case_id = ? ORDER BY message_number",
                (case_id,),
            ).fetchall()
        return [ChatMessage.model_validate_json(row["body_json"]) for row in rows]

    def cited_passage(self, case_id: str, citation_id: str) -> KnowledgePassage | None:
        with closing(connect(self._path)) as conn:
            row = conn.execute(
                "SELECT passage_json FROM chat_cited_passages WHERE case_id = ? AND citation_id = ?"
                " ORDER BY message_number DESC LIMIT 1",
                (case_id, citation_id),
            ).fetchone()
        return KnowledgePassage.model_validate_json(row["passage_json"]) if row else None

    def append(
        self,
        case_id: str,
        drafts: Sequence[ChatMessage],
        *,
        passages: Mapping[str, KnowledgePassage] | None = None,
    ) -> list[ChatMessage]:
        """Save messages together, numbering them after the thread's last message.
        A question and its reply land in one transaction, so a failure saves neither."""
        with closing(connect(self._path)) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                saved = self.append_in_transaction(conn, case_id, drafts, passages=passages)
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")
        return saved

    def append_in_transaction(
        self,
        conn: sqlite3.Connection,
        case_id: str,
        drafts: Sequence[ChatMessage],
        *,
        passages: Mapping[str, KnowledgePassage] | None = None,
    ) -> list[ChatMessage]:
        """Append using the caller's active SQLite write transaction."""
        row = conn.execute(
            "SELECT COALESCE(MAX(message_number), 0) FROM chat_messages WHERE case_id = ?",
            (case_id,),
        ).fetchone()
        saved = []
        for offset, draft in enumerate(drafts, start=1):
            number = int(row[0]) + offset
            message = draft.model_copy(update={"message_id": f"msg-{number}"})
            conn.execute(
                "INSERT INTO chat_messages"
                " (case_id, message_number, role, body_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (
                    case_id,
                    number,
                    message.role.value,
                    message.model_dump_json(),
                    message.created_at.isoformat(),
                ),
            )
            for citation in message.citations:
                passage = passages.get(citation.citation_id) if passages else None
                if passage is not None:
                    conn.execute(
                        "INSERT INTO chat_cited_passages"
                        " (case_id, message_number, citation_id, passage_json) VALUES (?, ?, ?, ?)",
                        (case_id, number, passage.citation_id, passage.model_dump_json()),
                    )
            saved.append(message)
        return saved
