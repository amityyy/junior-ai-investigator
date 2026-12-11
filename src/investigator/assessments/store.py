"""Saved assessment batches in local SQLite. The most recently loaded batch feeds the queue;
loading the same batch again replaces it, so load-replay can be rerun safely."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from investigator.assessments.reader import AssessmentsNotReadyError
from investigator.contracts.assessment_detail import AssessmentRecord
from investigator.contracts.assessments import AssessmentBatchInfo
from investigator.contracts.signal_guide import SignalGuide, SignalGuideNote
from investigator.storage.sqlite import connect


@dataclass(frozen=True, slots=True)
class StoredBatch:
    info: AssessmentBatchInfo
    referral_fingerprint: str


class AssessmentVersionConflict(Exception):
    def __init__(self, current_assessment_id: str) -> None:
        super().__init__(current_assessment_id)
        self.current_assessment_id = current_assessment_id


class AssessmentStore:
    def __init__(self, sqlite_path: Path) -> None:
        self._path = sqlite_path

    def save_batch(
        self,
        info: AssessmentBatchInfo,
        records: Sequence[AssessmentRecord],
        *,
        referral_fingerprint: str,
        guide: SignalGuide | None = None,
    ) -> None:
        loaded_at = datetime.now(UTC).isoformat(timespec="microseconds")
        with self._transaction() as conn:
            # The guide and every saved version go with the batch row (ON DELETE CASCADE).
            conn.execute("DELETE FROM assessment_batches WHERE batch_id = ?", (info.batch_id,))
            conn.execute(
                "INSERT INTO assessment_batches"
                " (batch_id, provenance, referral_fingerprint, info_json, loaded_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (
                    info.batch_id,
                    info.provenance.value,
                    referral_fingerprint,
                    info.model_dump_json(),
                    loaded_at,
                ),
            )
            conn.executemany(
                "INSERT INTO assessments"
                " (batch_id, case_id, version, assessment_id, kind, digest, record_json)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        info.batch_id,
                        record.summary.ref.case_id,
                        record.summary.ref.version,
                        record.summary.ref.assessment_id,
                        record.summary.ref.kind.value,
                        record.summary.ref.digest,
                        record.model_dump_json(),
                    )
                    for record in records
                ],
            )
            if guide is not None:
                conn.execute(
                    "INSERT INTO signal_guides (batch_id, guide_id, guide_json) VALUES (?, ?, ?)",
                    (info.batch_id, guide.guide_id, guide.model_dump_json()),
                )

    def signal_guide(self, batch_id: str) -> SignalGuide | None:
        with closing(connect(self._path)) as conn:
            row = conn.execute(
                "SELECT guide_json FROM signal_guides WHERE batch_id = ?", (batch_id,)
            ).fetchone()
        return SignalGuide.model_validate_json(row["guide_json"]) if row else None

    def guide_notes(self) -> list[SignalGuideNote]:
        """Every note on any guide, oldest first."""
        with closing(connect(self._path)) as conn:
            rows = conn.execute("SELECT * FROM signal_guide_notes ORDER BY note_number").fetchall()
        return [
            SignalGuideNote(
                note_number=row["note_number"],
                guide_id=row["guide_id"],
                signal=row["signal"],
                text=row["body"],
                author=row["author"],
                created_at=datetime.fromisoformat(row["created_at"]),
            )
            for row in rows
        ]

    def add_guide_note(
        self, *, guide_id: str, signal: str | None, text: str, author: str, created_at: datetime
    ) -> SignalGuideNote:
        with self._transaction() as conn:
            number = conn.execute(
                "SELECT COALESCE(MAX(note_number), 0) + 1 FROM signal_guide_notes"
            ).fetchone()[0]
            conn.execute(
                "INSERT INTO signal_guide_notes"
                " (note_number, guide_id, signal, body, author, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (number, guide_id, signal, text, author, created_at.isoformat()),
            )
        return SignalGuideNote(
            note_number=number,
            guide_id=guide_id,
            signal=signal,
            text=text,
            author=author,
            created_at=created_at,
        )

    @contextmanager
    def write_version(
        self, batch_id: str, record: AssessmentRecord, *, expected_assessment_id: str
    ) -> Iterator[sqlite3.Connection]:
        """Compare and append under one write lock; the caller also writes the thread marker."""
        ref = record.summary.ref
        with self._transaction() as conn:
            current = conn.execute(
                "SELECT batch_id, assessment_id FROM assessments"
                " WHERE batch_id = (SELECT batch_id FROM assessment_batches"
                "                   ORDER BY loaded_at DESC LIMIT 1)"
                " AND case_id = ? ORDER BY version DESC LIMIT 1",
                (ref.case_id,),
            ).fetchone()
            if current is None:
                raise AssessmentsNotReadyError("the current batch no longer has this case")
            if (
                current["batch_id"] != batch_id
                or current["assessment_id"] != expected_assessment_id
            ):
                raise AssessmentVersionConflict(current["assessment_id"])
            conn.execute(
                "INSERT INTO assessments"
                " (batch_id, case_id, version, assessment_id, kind, digest, record_json)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    batch_id,
                    ref.case_id,
                    ref.version,
                    ref.assessment_id,
                    ref.kind.value,
                    ref.digest,
                    record.model_dump_json(),
                ),
            )
            yield conn

    def current_batch(self) -> StoredBatch | None:
        with closing(connect(self._path)) as conn:
            row = conn.execute(
                "SELECT info_json, referral_fingerprint FROM assessment_batches"
                " ORDER BY loaded_at DESC LIMIT 1"
            ).fetchone()
        if row is None:
            return None
        return StoredBatch(
            info=AssessmentBatchInfo.model_validate_json(row["info_json"]),
            referral_fingerprint=row["referral_fingerprint"],
        )

    def current_records(self, batch_id: str) -> list[AssessmentRecord]:
        """The latest version of each case's assessment, in case ID order."""
        with closing(connect(self._path)) as conn:
            rows = conn.execute(
                "SELECT a.record_json FROM assessments AS a"
                " WHERE a.batch_id = ? AND a.version = ("
                "   SELECT MAX(b.version) FROM assessments AS b"
                "   WHERE b.batch_id = a.batch_id AND b.case_id = a.case_id)"
                " ORDER BY a.case_id",
                (batch_id,),
            ).fetchall()
        return [AssessmentRecord.model_validate_json(row["record_json"]) for row in rows]

    def case_records(self, batch_id: str, case_id: str) -> list[AssessmentRecord]:
        """Every saved version for one case, oldest first."""
        with closing(connect(self._path)) as conn:
            rows = conn.execute(
                "SELECT record_json FROM assessments WHERE batch_id = ? AND case_id = ?"
                " ORDER BY version",
                (batch_id, case_id),
            ).fetchall()
        return [AssessmentRecord.model_validate_json(row["record_json"]) for row in rows]

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with closing(connect(self._path)) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")
