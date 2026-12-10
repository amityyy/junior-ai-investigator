"""``baseline``: validate the referral file and print the rule baseline, lanes and holds."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from investigator.contracts.cases import Lane
from investigator.referrals import (
    REFERRALS_CSV_ENV,
    ReferralBatchError,
    ReferralSettings,
    load_referral_csv,
)
from investigator.rules import BaselineReport, evaluate_batch

_LANE_NAMES = {
    Lane.PRIORITY_REVIEW: "Priority review",
    Lane.VERIFY_NEXT: "Verify next",
    Lane.QUICK_REVIEW: "Quick review",
}


def register(subparsers: Any) -> None:
    parser: argparse.ArgumentParser = subparsers.add_parser(
        "baseline",
        help="Validate the referral file and print risk bands, lanes and safety holds.",
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=None,
        help=f"Referral CSV. Defaults to {REFERRALS_CSV_ENV} or data/sample_cases.csv.",
    )
    parser.add_argument(
        "--cases", action="store_true", help="Also list every case with its band and lane."
    )
    parser.set_defaults(handler=run)


def run(args: argparse.Namespace) -> int:
    path: Path = args.input or ReferralSettings.from_env().csv_path
    try:
        batch = load_referral_csv(path)
    except ReferralBatchError as exc:
        print(f"Cannot use referral file {path}:", file=sys.stderr)
        for issue in exc.issues:
            print(f"  - {issue.describe()}", file=sys.stderr)
        print(f"Pass --input PATH or set {REFERRALS_CSV_ENV}.", file=sys.stderr)
        return 1
    print(render_report(evaluate_batch(batch), path=path, list_cases=args.cases))
    return 0


def render_report(report: BaselineReport, *, path: Path, list_cases: bool = False) -> str:
    batch = report.batch
    lines = [
        f"Referral file: {path}",
        f"Cases: {len(batch.referrals)}  Claim numbers: {batch.claim_number_count}  "
        f"Fingerprint: {batch.fingerprint[:12]}",
        "",
        f"Validation issues: {len(batch.issues) or 'none'}",
        *(f"  - {issue.describe()}" for issue in batch.issues),
        "",
        "Rule baseline (review priority, not a fraud probability):",
        *(f"  {risk.value:<10} {count:>4}" for risk, count in report.risk_counts.items()),
        "",
        "Lanes (row amounts are context only, not unique-claim totals):",
        *(
            f"  {_LANE_NAMES[lane]:<16} {count:>4}  {_dollars(report.lane_amount_cents[lane])}"
            for lane, count in report.lane_counts.items()
        ),
        "",
        f"Safety holds: {len(report.held_cases) or 'none'}",
    ]
    for case in report.held_cases:
        for hold in case.holds:
            lines.append(f"  {case.case_id} [{hold.code.value}] {hold.message}")
    if list_cases:
        lines += ["", "Cases:"]
        for case in report.cases:
            closure = "closable" if case.closure.allowed else "closure blocked"
            lines.append(
                f"  {case.case_id:<8} {case.risk.value:<10} {_LANE_NAMES[case.lane]:<16} "
                f"{closure:<16} {case.baseline.reasons[0]}"
            )
    return "\n".join(lines)


def _dollars(cents: int) -> str:
    return f"${cents // 100:,}.{cents % 100:02d}"
