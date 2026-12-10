from __future__ import annotations

import pytest

from investigator.documents.claim_numbers import check_claim_numbers, claim_number_pattern


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("Claim LTC-2034786 approved", ["LTC-2034786"]),
        ("claim ltc-1111111.", ["ltc-1111111"]),
        ("LTC-20347861 has too many digits", []),
        ("XLTC-2034786 is part of a longer ID", []),
        ("LTC 2034786 uses a different separator", []),
        ("INV-2034786 is an invoice number", []),
    ],
)
def test_matches_the_shape_of_the_case_claim_number(text: str, found: list[str]) -> None:
    pattern = claim_number_pattern("LTC-2034786")

    assert pattern.findall(text) == found


def test_separates_this_case_from_other_claim_numbers_by_page() -> None:
    pages = [
        (1, "Re: LTC-2034786"),
        (2, "Also billed under ltc-9999999 and LTC-1234567"),
        (3, "LTC-9999999 again"),
    ]

    check = check_claim_numbers(pages, "LTC-2034786")

    assert check.mentions_case_claim_number
    assert dict(check.other_claim_numbers) == {"LTC-9999999": (2, 3), "LTC-1234567": (2,)}


def test_a_document_without_claim_numbers_mentions_none() -> None:
    check = check_claim_numbers([(1, "Attendance log")], "CLM-9001")

    assert not check.mentions_case_claim_number
    assert check.other_claim_numbers == {}
