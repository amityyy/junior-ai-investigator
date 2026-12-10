"""How the rest of the app gets referrals, so a database reader can replace the CSV later."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from investigator.referrals.csv_reader import load_referral_csv
from investigator.referrals.models import ReferralBatch


class ReferralReader(Protocol):
    def read_batch(self) -> ReferralBatch:
        """Return every referral, or raise ReferralBatchError if the batch cannot be used."""
        ...


@dataclass(frozen=True, slots=True)
class CsvReferralReader:
    path: Path

    def read_batch(self) -> ReferralBatch:
        return load_referral_csv(self.path)
