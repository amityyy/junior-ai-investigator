from __future__ import annotations

from pathlib import Path

import pytest

from investigator.contracts.cases import EvidenceValueStatus
from investigator.referrals import (
    CsvReferralReader,
    IssueCode,
    ReferralBatchError,
    ReferralField,
    ReferralNotFoundError,
    ReferralSettings,
    load_referral_csv,
    parse_referral_csv,
)
from tests.builders import HEADER, batch_of, csv_bytes, row
from tests.support import EDGE_CASES_CSV


def _codes(error: pytest.ExceptionInfo[ReferralBatchError]) -> set[IssueCode]:
    return {issue.code for issue in error.value.issues}


def test_reads_the_edge_case_fixture_with_its_byte_order_mark() -> None:
    assert EDGE_CASES_CSV.read_bytes().startswith(b"\xef\xbb\xbf")

    batch = CsvReferralReader(EDGE_CASES_CSV).read_batch()

    assert len(batch.referrals) == 19
    assert batch.referrals[0].case_id == "C9001"
    assert batch.source_id == "referral_csv"
    assert len(batch.fingerprint) == 64


def test_a_file_without_a_byte_order_mark_reads_the_same() -> None:
    with_bom = parse_referral_csv(csv_bytes([row()]))
    without_bom = parse_referral_csv(csv_bytes([row()], bom=False))

    assert with_bom.referrals == without_bom.referrals


def test_converts_the_claim_amount_to_integer_cents() -> None:
    referral = batch_of(row(claim_amount_usd="5949.07")).referrals[0]

    assert referral.claim_amount_cents == 594907


def test_a_blank_cell_is_missing_never_zero() -> None:
    batch = batch_of(row(weekly_visit_frequency=""))
    visits = batch.referrals[0].field(ReferralField.WEEKLY_VISIT_FREQUENCY)

    assert visits.status is EvidenceValueStatus.MISSING
    assert visits.value is None
    assert batch.referrals[0].number(ReferralField.WEEKLY_VISIT_FREQUENCY) is None
    assert [issue.code for issue in batch.issues] == [IssueCode.MISSING_VALUE]
    assert not batch.issues[0].blocking


def test_a_bad_cell_is_invalid_keeps_its_text_and_does_not_stop_the_batch() -> None:
    batch = batch_of(row(duplicate_service_billed="2"))
    flag = batch.referrals[0].field(ReferralField.DUPLICATE_SERVICE_BILLED)

    assert flag.status is EvidenceValueStatus.INVALID
    assert flag.raw == "2"
    assert flag.value is None
    assert flag.problem == "must be 0 or 1"
    assert batch.issues[0].code is IssueCode.INVALID_VALUE
    assert "Duplicate service billed" in batch.issues[0].describe()


def test_keeps_line_and_column_provenance() -> None:
    batch = load_referral_csv(EDGE_CASES_CSV)
    referral = batch.get("C9011")
    visits = referral.field(ReferralField.WEEKLY_VISIT_FREQUENCY)

    assert referral.line_number == 12
    assert (visits.line_number, visits.column_number) == (12, 8)
    assert batch.issues[0].line_number == 12


def test_accepts_columns_in_any_order_and_skips_blank_lines() -> None:
    header = list(reversed(HEADER))
    data = csv_bytes([row()], header=header) + b"\n,,,\n"

    batch = parse_referral_csv(data)

    assert batch.referrals[0].care_type == "Adult Day Care"


def test_a_short_row_reads_its_trailing_cells_as_missing() -> None:
    data = csv_bytes([]) + b"C9600,CLM-9600,2025-09-01\n"

    referral = parse_referral_csv(data).referrals[0]

    assert referral.field(ReferralField.STATE).status is EvidenceValueStatus.MISSING


def test_links_repeated_claim_numbers_without_merging_the_cases() -> None:
    batch = batch_of(
        row(case_id="C9601", claim_number="CLM-SAME"),
        row(case_id="C9602", claim_number="CLM-SAME"),
        row(case_id="C9603", claim_number="CLM-OTHER"),
    )

    assert len(batch.referrals) == 3
    assert batch.claim_number_count == 2
    assert batch.shared_claim_numbers == {"CLM-SAME": ("C9601", "C9602")}
    assert batch.cases_sharing_claim_number("C9601") == ("C9602",)
    assert batch.cases_sharing_claim_number("C9603") == ()


def test_get_raises_for_an_unknown_case() -> None:
    with pytest.raises(ReferralNotFoundError):
        batch_of(row()).get("C9999")


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"", IssueCode.EMPTY_INPUT),
        (b"\xef\xbb\xbf\n\n", IssueCode.EMPTY_INPUT),
        (csv_bytes([]), IssueCode.EMPTY_INPUT),
        (b"\xff\xfe\x00c", IssueCode.UNREADABLE_FILE),
        (csv_bytes([row()], header=HEADER[:-1]), IssueCode.MISSING_HEADER),
        (csv_bytes([row()], header=[*HEADER, "notes"]), IssueCode.UNKNOWN_HEADER),
        (csv_bytes([row()], header=[*HEADER, "state"]), IssueCode.DUPLICATE_HEADER),
        (csv_bytes([row(case_id="")]), IssueCode.MISSING_KEY),
        (csv_bytes([row(claim_number="")]), IssueCode.MISSING_KEY),
        (csv_bytes([row(case_id="C 9001")]), IssueCode.INVALID_KEY),
        (csv_bytes([row(case_id="C9001"), row(case_id="C9001")]), IssueCode.DUPLICATE_CASE_ID),
        (csv_bytes([row()]) + b"C9601,CLM-1" + b",0" * 15 + b",extra\n", IssueCode.EXTRA_CELLS),
    ],
)
def test_batch_level_problems_stop_the_load(data: bytes, code: IssueCode) -> None:
    with pytest.raises(ReferralBatchError) as error:
        parse_referral_csv(data)

    assert code in _codes(error)
    assert all(issue.blocking for issue in error.value.issues if issue.code is code)


def test_reports_every_blocking_problem_at_once() -> None:
    data = csv_bytes([row(case_id="C9001"), row(case_id="C9001"), row(claim_number="")])

    with pytest.raises(ReferralBatchError) as error:
        parse_referral_csv(data)

    assert _codes(error) == {IssueCode.DUPLICATE_CASE_ID, IssueCode.MISSING_KEY}
    assert "line 3" in str(error.value)


def test_a_missing_file_is_a_batch_error(tmp_path: Path) -> None:
    with pytest.raises(ReferralBatchError) as error:
        load_referral_csv(tmp_path / "absent.csv")

    assert _codes(error) == {IssueCode.FILE_NOT_FOUND}


def test_settings_read_the_csv_path_from_the_environment() -> None:
    assert ReferralSettings.from_env({}).csv_path == Path("data") / "sample_cases.csv"
    assert ReferralSettings.from_env({"INVESTIGATOR_REFERRALS_CSV": "  "}).csv_path == Path(
        "data", "sample_cases.csv"
    )
    configured = ReferralSettings.from_env({"INVESTIGATOR_REFERRALS_CSV": "x/cases.csv"})
    assert configured.csv_path == Path("x") / "cases.csv"
