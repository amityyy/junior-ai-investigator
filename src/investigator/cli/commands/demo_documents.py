"""``demo-documents``: write two SYNTHETIC PDFs for the reassessment walkthrough. They reuse claim
numbers from the referral file; the committed copies in data/demo/ were made this way."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pymupdf

from investigator.cli.commands._assessment_setup import read_referrals
from investigator.referrals import Referral, ReferralNotFoundError, ReferralSettings

DEFAULT_OUTPUT = Path("data") / "demo"
_BANNER = "SYNTHETIC DEMO DOCUMENT - written by `investigator demo-documents`, not supplied data."


def _corrected_invoice(referral: Referral) -> list[str]:
    day = referral.claim_date
    voided = f" on {day + timedelta(days=3):%Y-%m-%d}" if day else ""
    return [
        f"Corrected invoice for claim {referral.claim_number} ({referral.care_type or 'care'}).\n\n"
        f"The original submission listed the same aide visit on {day or 'the service date'} twice"
        " (lines 3 and 4). Line 4 was a duplicate entry and was voided by the agency"
        f"{voided}.\n\nRemittance summary: one payment for the visit; the duplicate line was"
        " reversed before payment. Net amount paid for the visit: one unit.",
    ]


def _attendance_log(referral: Referral) -> list[str]:
    week = f"the week of {referral.claim_date}" if referral.claim_date else "the claim week"
    return [
        f"Attendance sign-in log for claim {referral.claim_number}, {week}"
        f" ({referral.care_type or 'care'}).\n\nMonday: signed in 09:05, signed out 15:10.\n"
        "Tuesday: absent.\nWednesday: signed in 09:20, signed out 14:55.\nThursday: absent.\n"
        "Friday: signed in 09:00, signed out 15:00.\nSaturday and Sunday: centre closed.\n\n"
        "Total days attended this week: 3.",
    ]


# The walkthrough cases: one document that could lower concern and one that could raise it.
DEMOS: dict[str, tuple[str, Callable[[Referral], list[str]]]] = {
    "C1050": ("C1050-corrected-invoice.pdf", _corrected_invoice),
    "C1037": ("C1037-attendance-log.pdf", _attendance_log),
}


def render_pdf(pages: list[str]) -> bytes:
    document = pymupdf.open()
    for text in pages:
        page = document.new_page()
        page.insert_textbox(pymupdf.Rect(48, 48, 564, 744), f"{_BANNER}\n\n{text}", fontsize=10)
    return bytes(document.tobytes())


def register(subparsers: Any) -> None:
    parser: argparse.ArgumentParser = subparsers.add_parser(
        "demo-documents",
        help="Write synthetic PDFs to upload in the reassessment walkthrough (C1050, C1037).",
    )
    parser.add_argument("--input", type=Path, default=None, help="Referral CSV.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.set_defaults(handler=run)


def run(args: argparse.Namespace) -> int:
    referrals = read_referrals(args.input or ReferralSettings.from_env().csv_path)
    if referrals is None:
        return 1
    args.output.mkdir(parents=True, exist_ok=True)
    written = 0
    for case_id, (file_name, pages) in DEMOS.items():
        try:
            referral = referrals.get(case_id)
        except ReferralNotFoundError:
            print(f"Skipped {case_id}: not in the referral file.")
            continue
        path = args.output / file_name
        path.write_bytes(render_pdf(pages(referral)))
        print(f"Wrote {path}")
        written += 1
    return 0 if written else 1
