"""Which data sources exist, and whether each one can answer at all. A source that is not
supplied or connected reads as unknown, never as "no records"."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from investigator.contracts.common import (
    KnownReasonCode,
    SourceAvailability,
    SourceKind,
    SourceStatus,
)
from investigator.referrals.csv_reader import REFERRAL_SOURCE_ID, REFERRAL_SOURCE_NAME

INVESTIGATOR_UPLOAD_SOURCE_ID = "investigator_upload"
PAYMENTS_SOURCE_ID = "payments"
POLICY_SOURCE_ID = "policy"
INVESTIGATION_HISTORY_SOURCE_ID = "investigation_history"


class DuplicateSourceError(ValueError):
    pass


class UnknownSourceError(LookupError):
    pass


@dataclass(frozen=True, slots=True)
class SourceRegistry:
    """Immutable, ordered registry. Features add sources with ``with_source``."""

    sources: tuple[SourceAvailability, ...] = ()

    def __post_init__(self) -> None:
        ids = [source.source_id for source in self.sources]
        duplicates = sorted({source_id for source_id in ids if ids.count(source_id) > 1})
        if duplicates:
            raise DuplicateSourceError(f"sources registered twice: {', '.join(duplicates)}")

    def with_source(self, source: SourceAvailability) -> SourceRegistry:
        return SourceRegistry((*self.sources, source))

    def with_sources(self, sources: Iterable[SourceAvailability]) -> SourceRegistry:
        return SourceRegistry((*self.sources, *sources))

    def list(self) -> list[SourceAvailability]:
        return list(self.sources)

    def get(self, source_id: str) -> SourceAvailability:
        for source in self.sources:
            if source.source_id == source_id:
                return source
        raise UnknownSourceError(source_id)


def default_source_registry() -> SourceRegistry:
    """Sources in this prototype. Public guidance is registered by PR #5, not here."""
    return SourceRegistry(
        (
            SourceAvailability(
                source_id=REFERRAL_SOURCE_ID,
                kind=SourceKind.REFERRALS,
                display_name=REFERRAL_SOURCE_NAME,
                status=SourceStatus.AVAILABLE,
            ),
            _unavailable(
                INVESTIGATOR_UPLOAD_SOURCE_ID,
                SourceKind.DOCUMENTS,
                "Investigator uploads",
                KnownReasonCode.NOT_SUPPLIED,
            ),
            _unavailable(
                PAYMENTS_SOURCE_ID,
                SourceKind.PAYMENTS,
                "Payment records",
                KnownReasonCode.NOT_CONNECTED,
            ),
            _unavailable(
                POLICY_SOURCE_ID, SourceKind.POLICY, "Policy records", KnownReasonCode.NOT_CONNECTED
            ),
            _unavailable(
                INVESTIGATION_HISTORY_SOURCE_ID,
                SourceKind.INVESTIGATION_HISTORY,
                "Investigation history",
                KnownReasonCode.NOT_CONNECTED,
            ),
        )
    )


def _unavailable(
    source_id: str, kind: SourceKind, display_name: str, reason: KnownReasonCode
) -> SourceAvailability:
    return SourceAvailability(
        source_id=source_id,
        kind=kind,
        display_name=display_name,
        status=SourceStatus.UNAVAILABLE,
        reason_code=reason.value,
    )
