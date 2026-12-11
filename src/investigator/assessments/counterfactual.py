"""Counterfactual checks: change one or two inputs of a real case, rerun the same model with the
same signal guide, and check that the call moves the way the change should move it. This shows
the AI is reading the evidence, not repeating fixed answers for the 50 supplied cases."""

from __future__ import annotations

import csv
import io
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, TypeAdapter

from investigator.assessments.triage import Triage
from investigator.contracts.assessment_detail import AssessmentRecord, ThreadStrength
from investigator.contracts.assessments import RiskLevel
from investigator.contracts.common import CaseId, ContractModel
from investigator.contracts.signal_guide import SignalGuide
from investigator.referrals import load_referral_csv
from investigator.rules import evaluate_batch

DEFAULT_COUNTERFACTUALS_PATH = Path("data") / "evaluation" / "counterfactuals.json"

Expectation = Literal["higher", "lower", "same", "not_higher", "not_lower"]
_RANK = {RiskLevel.LOW: 0, RiskLevel.MODERATE: 1, RiskLevel.UNCERTAIN: 1, RiskLevel.HIGH: 2}


class Counterfactual(ContractModel):
    id: Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]{3,64}$")]
    case_id: CaseId
    changes: dict[str, str] = Field(min_length=1)
    why: Annotated[str, StringConstraints(min_length=1, max_length=400)]
    expect: Expectation


@dataclass(frozen=True, slots=True)
class CounterfactualResult:
    item: Counterfactual
    base: AssessmentRecord
    variant: AssessmentRecord

    @property
    def passed(self) -> bool:
        if self.base.draft is None or self.variant.draft is None:
            return False
        before = _RANK[self.base.summary.risk_level]
        after = _RANK[self.variant.summary.risk_level]
        return {
            "higher": after > before,
            "lower": after < before,
            "same": after == before,
            "not_higher": after <= before,
            "not_lower": after >= before,
        }[self.item.expect]


def load_counterfactuals(path: Path = DEFAULT_COUNTERFACTUALS_PATH) -> list[Counterfactual]:
    return TypeAdapter(list[Counterfactual]).validate_json(path.read_text(encoding="utf-8"))


def run_counterfactuals(
    triage: Triage, csv_path: Path, items: Sequence[Counterfactual], guide: SignalGuide
) -> list[CounterfactualResult]:
    """Base cases and variants run in the same session with the same guide, so only the
    changed inputs differ. The variant's same-setting positions are recomputed from its file."""
    base_report = evaluate_batch(load_referral_csv(csv_path))
    case_ids = sorted({item.case_id for item in items})
    base = {
        r.summary.ref.case_id: r
        for r in triage.run(base_report, case_ids=case_ids, guide=guide).records
    }
    text = csv_path.read_text(encoding="utf-8-sig")
    results = []
    for item in items:
        with tempfile.TemporaryDirectory() as folder:
            variant_csv = Path(folder) / "referrals.csv"
            variant_csv.write_text(_changed(text, item), encoding="utf-8")
            report = evaluate_batch(load_referral_csv(variant_csv))
            record = triage.run(report, case_ids=[item.case_id], guide=guide).records[0]
        results.append(CounterfactualResult(item, base[item.case_id], record))
    return results


def strongest_thread(record: AssessmentRecord) -> str:
    threads = record.draft.concern_threads if record.draft else []
    for strength in ThreadStrength:
        if any(thread.strength is strength for thread in threads):
            return strength.value
    return "none"


def _changed(text: str, item: Counterfactual) -> str:
    reader = csv.DictReader(io.StringIO(text))
    fields = list(reader.fieldnames or [])
    unknown = sorted(set(item.changes) - set(fields))
    if unknown:
        raise ValueError(f"{item.id} changes unknown columns: {', '.join(unknown)}")
    rows = list(reader)
    if not any(row["case_id"] == item.case_id for row in rows):
        raise ValueError(f"{item.id} names {item.case_id}, which is not in the file")
    for row in rows:
        if row["case_id"] == item.case_id:
            row.update(item.changes)
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()
