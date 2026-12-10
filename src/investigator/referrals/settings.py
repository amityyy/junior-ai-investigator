"""Where the referral file lives. Set ``INVESTIGATOR_REFERRALS_CSV`` to read another file."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from investigator.config import env_value

REFERRALS_CSV_ENV = "INVESTIGATOR_REFERRALS_CSV"
DEFAULT_REFERRALS_CSV = Path("data") / "sample_cases.csv"


@dataclass(frozen=True, slots=True)
class ReferralSettings:
    csv_path: Path = DEFAULT_REFERRALS_CSV

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> ReferralSettings:
        return cls(csv_path=Path(env_value(REFERRALS_CSV_ENV, environ) or DEFAULT_REFERRALS_CSV))
