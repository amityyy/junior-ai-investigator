"""Builders for synthetic test inputs: referral rows (default: a quiet Adult Day Care case, Low)
and documents. Every generated document says SYNTHETIC so it is never mistaken for a record."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Mapping, Sequence

import pymupdf

from investigator.referrals import ReferralBatch, ReferralField, parse_referral_csv

HEADER = tuple(field.value for field in ReferralField)

QUIET_ROW: Mapping[str, str] = {
    "case_id": "C9500",
    "claim_number": "CLM-9500",
    "claim_date": "2025-09-01",
    "care_type": "Adult Day Care",
    "claim_amount_usd": "1000.00",
    "state": "TX",
    "duplicate_service_billed": "0",
    "weekly_visit_frequency": "3",
    "member_provider_distance_miles": "5",
    "prior_claims_last_12mo": "0",
    "shared_contact_with_provider": "0",
    "weekend_billing_ratio": "0.05",
    "amount_vs_peer_avg_pct": "0",
    "round_dollar_billing_ratio": "0.10",
    "recent_policy_change_flag": "0",
    "service_overlap_other_provider": "0",
}


def row(**overrides: str) -> dict[str, str]:
    unknown = set(overrides) - set(HEADER)
    if unknown:
        raise KeyError(f"not referral columns: {sorted(unknown)}")
    return {**QUIET_ROW, **overrides}


def csv_bytes(
    rows: Iterable[Mapping[str, str]], *, header: Iterable[str] = HEADER, bom: bool = True
) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    columns = list(header)
    writer.writerow(columns)
    for values in rows:
        writer.writerow([values.get(column, "") for column in columns])
    data = buffer.getvalue().encode("utf-8")
    return (b"\xef\xbb\xbf" + data) if bom else data


def batch_of(*rows: Mapping[str, str]) -> ReferralBatch:
    return parse_referral_csv(csv_bytes(rows))


def pdf_bytes(pages: Sequence[str | None], *, encrypted: bool = False) -> bytes:
    """A PDF with one page per item; None makes a page with no text, like a scan."""
    document = pymupdf.open()
    for text in pages:
        page = document.new_page()
        if text is not None:
            page.insert_textbox(pymupdf.Rect(36, 36, 576, 756), f"SYNTHETIC\n{text}", fontsize=9)
    if not encrypted:
        return bytes(document.tobytes())
    # A throwaway lock for the synthetic encrypted-PDF case; it protects nothing.
    lock = "synthetic-lock"
    return bytes(
        document.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=lock, owner_pw=lock)
    )


def image_bytes(kind: str = "png") -> bytes:
    """A tiny valid PNG or JPG."""
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 4, 4), False)
    return bytes(pixmap.tobytes(kind))
