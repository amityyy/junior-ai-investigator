"""Review records in local SQLite. Everything is keyed by case ID and appended, never edited,
so the history of what an investigator decided, and on which assessment, is kept."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from investigator.contracts.assessments import AssessmentKind, RiskLevel, TriageCall
from investigator.contracts.cases import Lane, ReviewStatus
from investigator.contracts.citations import investigator_note_citation
from investigator.contracts.review import (
    AssessmentSnapshot,
    CaseNote,
    DispositionRecord,
    DispositionSource,
    FindingDecision,
    FindingVerdict,
    LaneOverride,
)
from investigator.storage.sqlite import connect

# A prototype sampling assumption: a supervisor takes a second look at every Nth quick close.
SECOND_LOOK_EVERY = 10


@dataclass(frozen=True, slots=True)
class SavedRecordsRequest:
    version: int
    body: str
    assessment_id: str
    saved_by: str
    saved_at: datetime


class ReviewWriter:
    """Writes inside one ``BEGIN IMMEDIATE`` transaction, so numbering cannot race."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def add_disposition(
        self,
        *,
        case_id: str,
        status: ReviewStatus,
        reason: str,
        source: DispositionSource,
        assessment: AssessmentSnapshot,
        decided_by: str,
        decided_at: datetime,
    ) -> DispositionRecord:
        number = self._next("case_dispositions", "disposition_number", case_id)
        second_look = False
        # Counted across all cases: every Nth Quick review closure overall is sampled.
        if source is DispositionSource.QUICK_REVIEW:
            closed = self._connection.execute(
                "SELECT COUNT(*) FROM case_dispositions WHERE source = 'quick_review'"
                " AND status = 'no_further_siu_work'"
            ).fetchone()[0]
            second_look = (int(closed) + 1) % SECOND_LOOK_EVERY == 0
        self._connection.execute(
            """
            INSERT INTO case_dispositions (
                case_id, disposition_number, status, reason, source, second_look,
                assessment_id, assessment_digest, assessment_kind, ai_risk_level,
                ai_triage_call, ai_first_step, decided_by, decided_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                case_id,
                number,
                status.value,
                reason,
                source.value,
                second_look,
                assessment.assessment_id,
                assessment.digest,
                assessment.kind.value,
                assessment.risk_level.value,
                assessment.triage_call.value if assessment.triage_call else None,
                assessment.first_step,
                decided_by,
                decided_at.isoformat(),
            ),
        )
        return DispositionRecord(
            disposition_id=f"disp-{number}",
            case_id=case_id,
            status=status,
            reason=reason,
            source=source,
            second_look=second_look,
            assessment=assessment,
            decided_by=decided_by,
            decided_at=decided_at,
        )

    def add_note(
        self, *, case_id: str, text: str, assessment_id: str, author: str, created_at: datetime
    ) -> CaseNote:
        number = self._next("case_notes", "note_number", case_id)
        self._connection.execute(
            "INSERT INTO case_notes (case_id, note_number, body, assessment_id, author, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (case_id, number, text, assessment_id, author, created_at.isoformat()),
        )
        return _note_from(case_id, number, text, assessment_id, author, created_at)

    def lane_override(self, case_id: str) -> LaneOverride | None:
        row = self._connection.execute(
            "SELECT * FROM case_lane_overrides WHERE case_id = ?", (case_id,)
        ).fetchone()
        return None if row is None else _lane_override(row)

    def add_lane_override(self, override: LaneOverride) -> None:
        self._connection.execute(
            "INSERT INTO case_lane_overrides (case_id, from_lane, to_lane, reason, assessment_id,"
            " decided_by, decided_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                override.case_id,
                override.from_lane.value,
                override.to_lane.value,
                override.reason,
                override.assessment_id,
                override.decided_by,
                override.decided_at.isoformat(),
            ),
        )

    def add_records_request(
        self, *, case_id: str, body: str, assessment_id: str, saved_by: str, saved_at: datetime
    ) -> SavedRecordsRequest:
        version = self._next("case_records_requests", "version", case_id)
        self._connection.execute(
            "INSERT INTO case_records_requests (case_id, version, body, assessment_id, saved_by,"
            " saved_at) VALUES (?, ?, ?, ?, ?, ?)",
            (case_id, version, body, assessment_id, saved_by, saved_at.isoformat()),
        )
        return SavedRecordsRequest(version, body, assessment_id, saved_by, saved_at)

    def add_finding_decision(self, decision: FindingDecision) -> None:
        number = self._next("case_finding_decisions", "decision_number", decision.case_id)
        self._connection.execute(
            "INSERT INTO case_finding_decisions (case_id, decision_number, finding_id, verdict,"
            " reason, finding_text, assessment_id, assessment_digest, decided_by, decided_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                decision.case_id,
                number,
                decision.finding_id,
                decision.verdict.value,
                decision.reason,
                decision.finding_text,
                decision.assessment_id,
                decision.assessment_digest,
                decision.decided_by,
                decision.decided_at.isoformat(),
            ),
        )

    def _next(self, table: str, column: str, case_id: str) -> int:
        # Table and column names come from this module only, never from a request.
        row = self._connection.execute(
            f"SELECT COALESCE(MAX({column}), 0) + 1 FROM {table} WHERE case_id = ?",  # noqa: S608
            (case_id,),
        ).fetchone()
        return int(row[0])


class SqliteReviewRepository:
    def __init__(self, sqlite_path: Path) -> None:
        self._path = sqlite_path

    @contextmanager
    def write(self) -> Iterator[ReviewWriter]:
        with closing(connect(self._path)) as connection:
            # IMMEDIATE takes the write lock before numbering reads the current maximum.
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield ReviewWriter(connection)
            except BaseException:
                connection.execute("ROLLBACK")
                raise
            connection.execute("COMMIT")

    def dispositions(self, case_id: str) -> list[DispositionRecord]:
        with closing(connect(self._path)) as connection:
            rows = connection.execute(
                "SELECT * FROM case_dispositions WHERE case_id = ?"
                " ORDER BY disposition_number DESC",
                (case_id,),
            ).fetchall()
        return [_disposition(row) for row in rows]

    def notes(self, case_id: str) -> list[CaseNote]:
        with closing(connect(self._path)) as connection:
            rows = connection.execute(
                "SELECT * FROM case_notes WHERE case_id = ? ORDER BY note_number DESC", (case_id,)
            ).fetchall()
        return [
            _note_from(
                case_id,
                row["note_number"],
                row["body"],
                row["assessment_id"],
                row["author"],
                datetime.fromisoformat(row["created_at"]),
            )
            for row in rows
        ]

    def lane_override(self, case_id: str) -> LaneOverride | None:
        # Reuses the writer's query on a plain connection; no transaction is opened.
        with closing(connect(self._path)) as connection:
            return ReviewWriter(connection).lane_override(case_id)

    def latest_statuses(self) -> dict[str, ReviewStatus]:
        """The current human status of every case that has a decision."""
        with closing(connect(self._path)) as connection:
            # The newest decision per case wins; older rows stay as history.
            rows = connection.execute(
                "SELECT d.case_id, d.status FROM case_dispositions AS d"
                " WHERE d.disposition_number = (SELECT MAX(x.disposition_number)"
                " FROM case_dispositions AS x WHERE x.case_id = d.case_id)"
            ).fetchall()
        return {row["case_id"]: ReviewStatus(row["status"]) for row in rows}

    def lane_overrides(self) -> dict[str, Lane]:
        with closing(connect(self._path)) as connection:
            rows = connection.execute("SELECT case_id, to_lane FROM case_lane_overrides").fetchall()
        return {row["case_id"]: Lane(row["to_lane"]) for row in rows}

    def finding_decisions(self, case_id: str, assessment_id: str) -> list[FindingDecision]:
        """The latest verdict per finding on one assessment version, in finding order."""
        with closing(connect(self._path)) as connection:
            rows = connection.execute(
                "SELECT * FROM case_finding_decisions WHERE case_id = ? AND assessment_id = ?"
                " ORDER BY decision_number",
                (case_id, assessment_id),
            ).fetchall()
        # Later rows overwrite earlier ones, so each finding keeps its newest verdict.
        latest = {row["finding_id"]: _finding_decision(row) for row in rows}
        return [latest[key] for key in sorted(latest)]

    def latest_records_request(self, case_id: str) -> SavedRecordsRequest | None:
        with closing(connect(self._path)) as connection:
            row = connection.execute(
                "SELECT * FROM case_records_requests WHERE case_id = ?"
                " ORDER BY version DESC LIMIT 1",
                (case_id,),
            ).fetchone()
        if row is None:
            return None
        return SavedRecordsRequest(
            version=row["version"],
            body=row["body"],
            assessment_id=row["assessment_id"],
            saved_by=row["saved_by"],
            saved_at=datetime.fromisoformat(row["saved_at"]),
        )


def _note_from(
    case_id: str, number: int, text: str, assessment_id: str, author: str, created_at: datetime
) -> CaseNote:
    note_id = f"note-{number}"
    return CaseNote(
        note_id=note_id,
        citation_id=investigator_note_citation(case_id, note_id),
        case_id=case_id,
        text=text,
        assessment_id=assessment_id,
        author=author,
        created_at=created_at,
    )


def _disposition(row: sqlite3.Row) -> DispositionRecord:
    return DispositionRecord(
        disposition_id=f"disp-{row['disposition_number']}",
        case_id=row["case_id"],
        status=ReviewStatus(row["status"]),
        reason=row["reason"],
        source=DispositionSource(row["source"]),
        second_look=bool(row["second_look"]),
        assessment=AssessmentSnapshot(
            assessment_id=row["assessment_id"],
            digest=row["assessment_digest"],
            kind=AssessmentKind(row["assessment_kind"]),
            risk_level=RiskLevel(row["ai_risk_level"]),
            triage_call=TriageCall(row["ai_triage_call"]) if row["ai_triage_call"] else None,
            first_step=row["ai_first_step"],
        ),
        decided_by=row["decided_by"],
        decided_at=datetime.fromisoformat(row["decided_at"]),
    )


def _lane_override(row: sqlite3.Row) -> LaneOverride:
    return LaneOverride(
        case_id=row["case_id"],
        from_lane=Lane(row["from_lane"]),
        to_lane=Lane(row["to_lane"]),
        reason=row["reason"],
        assessment_id=row["assessment_id"],
        decided_by=row["decided_by"],
        decided_at=datetime.fromisoformat(row["decided_at"]),
    )


def _finding_decision(row: sqlite3.Row) -> FindingDecision:
    return FindingDecision(
        finding_id=row["finding_id"],
        case_id=row["case_id"],
        verdict=FindingVerdict(row["verdict"]),
        reason=row["reason"],
        finding_text=row["finding_text"],
        assessment_id=row["assessment_id"],
        assessment_digest=row["assessment_digest"],
        decided_by=row["decided_by"],
        decided_at=datetime.fromisoformat(row["decided_at"]),
    )
