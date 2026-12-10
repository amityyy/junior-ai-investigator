"""Shared identifiers and source-availability shapes used across the API, CLI and AI tools."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Generic, Self, TypeVar

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

CASE_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$"
REASON_CODE_PATTERN = r"^[a-z][a-z0-9_]{0,63}$"

CaseId = Annotated[str, StringConstraints(pattern=CASE_ID_PATTERN)]
"""A referral case ID such as ``C1050``. Restricted so it is safe in URLs, file names and IDs."""

ReasonCode = Annotated[str, StringConstraints(pattern=REASON_CODE_PATTERN)]
"""A stable, machine-readable reason such as ``not_connected`` or ``no_records``."""

SourceId = Annotated[str, StringConstraints(pattern=REASON_CODE_PATTERN)]
"""A registered source such as ``referral_csv`` or ``investigator_upload``."""

T = TypeVar("T")


class ContractModel(BaseModel):
    """Base for API contracts: unknown fields fail loudly, and defaulted fields stay required
    in the schema because they are always serialized, so TypeScript types are not optional."""

    model_config = ConfigDict(
        extra="forbid", frozen=True, json_schema_serialization_defaults_required=True
    )


class SourceStatus(StrEnum):
    """Outcome of asking one source about one case. ``empty``: working source, no match;
    ``unavailable``: not supplied or connected, so unknown; ``error``: the read failed."""

    AVAILABLE = "available"
    EMPTY = "empty"
    UNAVAILABLE = "unavailable"
    ERROR = "error"


class SourceKind(StrEnum):
    REFERRALS = "referrals"
    DOCUMENTS = "documents"
    PAYMENTS = "payments"
    POLICY = "policy"
    INVESTIGATION_HISTORY = "investigation_history"
    PUBLIC_GUIDANCE = "public_guidance"


class CareSetting(StrEnum):
    """Care-setting groups from the screening table, shared by the rules and public guidance."""

    ADULT_DAY = "adult_day"
    IN_HOME = "in_home"
    RESIDENTIAL = "residential"


class KnownReasonCode(StrEnum):
    """Reason codes used by more than one feature. Features may add their own codes."""

    NOT_SUPPLIED = "not_supplied"
    NOT_CONNECTED = "not_connected"
    NO_RECORDS = "no_records"
    READ_FAILED = "read_failed"
    NOT_GENERATED = "not_generated"


class SourceAvailability(ContractModel):
    """What a single source reported for a case, without the data itself."""

    source_id: SourceId
    kind: SourceKind
    display_name: Annotated[str, StringConstraints(min_length=1, max_length=120)]
    status: SourceStatus
    reason_code: ReasonCode | None = None

    @model_validator(mode="after")
    def _reason_matches_status(self) -> Self:
        _check_reason(self.status, self.reason_code)
        return self


class ReadResult(ContractModel, Generic[T]):
    """The single result format every source read returns: on screen, in prompts and in tools."""

    status: SourceStatus
    source_id: SourceId
    data: T | None = None
    reason_code: ReasonCode | None = None

    @model_validator(mode="after")
    def _data_matches_status(self) -> Self:
        if self.status is SourceStatus.AVAILABLE and self.data is None:
            raise ValueError("an available result must include data")
        if self.status is not SourceStatus.AVAILABLE and self.data is not None:
            raise ValueError(f"a {self.status.value} result must not include data")
        _check_reason(self.status, self.reason_code)
        return self


def _check_reason(status: SourceStatus, reason_code: str | None) -> None:
    if status is SourceStatus.AVAILABLE and reason_code is not None:
        raise ValueError("an available source must not have a reason_code")
    if status is not SourceStatus.AVAILABLE and reason_code is None:
        raise ValueError(f"a {status.value} source must explain itself with a reason_code")
