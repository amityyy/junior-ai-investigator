"""Find claim numbers a document mentions. Numbers are matched by the shape of this case's
claim number (LTC-2034786 matches LTC-#######), so unrelated IDs are not flagged."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

# Splits a claim number into letter runs, digit runs and single separators.
_TOKENS = re.compile(r"[A-Za-z]+|\d+|[^A-Za-z\d]")


@dataclass(frozen=True, slots=True)
class ClaimNumberCheck:
    mentions_case_claim_number: bool
    # Other claim numbers found, with the pages they appear on.
    other_claim_numbers: Mapping[str, tuple[int, ...]]


def claim_number_pattern(claim_number: str) -> re.Pattern[str]:
    # Letters and separators stay literal; each digit run matches any digits of the same length.
    parts = (
        rf"\d{{{len(token)}}}" if token.isdigit() else re.escape(token)
        for token in _TOKENS.findall(claim_number)
    )
    # The lookarounds stop a match inside a longer ID such as XLTC-20347861.
    return re.compile(rf"(?<![A-Za-z0-9]){''.join(parts)}(?![A-Za-z0-9])", re.IGNORECASE)


def check_claim_numbers(pages: Iterable[tuple[int, str]], claim_number: str) -> ClaimNumberCheck:
    """Scan ``(page_number, text)`` pairs for this case's claim number and any other."""
    pattern = claim_number_pattern(claim_number)
    own = claim_number.upper()
    mentions_own = False
    others: dict[str, list[int]] = {}
    for page_number, text in pages:
        for match in pattern.finditer(text):
            # Upper-case so "ltc-2034786" in the text counts as this case's own number.
            found = match.group(0).upper()
            if found == own:
                mentions_own = True
                continue
            found_on = others.setdefault(found, [])
            if page_number not in found_on:
                found_on.append(page_number)
    return ClaimNumberCheck(
        mentions_case_claim_number=mentions_own,
        other_claim_numbers=MappingProxyType(
            {number: tuple(found_on) for number, found_on in others.items()}
        ),
    )
