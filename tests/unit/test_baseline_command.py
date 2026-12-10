from __future__ import annotations

from pathlib import Path

import pytest

from investigator.cli import main
from tests.builders import csv_bytes, row
from tests.support import EDGE_CASES_CSV


def test_prints_validation_issues_bands_lanes_and_holds(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["baseline", "--input", str(EDGE_CASES_CSV)]) == 0

    out = capsys.readouterr().out
    assert "Cases: 19  Claim numbers: 18" in out
    assert "line 12, C9011: Weekly visit frequency is blank" in out
    assert "high          2" in out
    assert "uncertain     5" in out
    assert "Priority review     2" in out
    assert "C9009 [shared_claim_number]" in out
    assert "C9011 [missing_required_input]" in out
    assert "C9001 " not in out


def test_lists_each_case_on_request(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["baseline", "--input", str(EDGE_CASES_CSV), "--cases"]) == 0

    out = capsys.readouterr().out
    assert "C9010    high       Priority review  closure blocked" in out
    assert "C9001    low        Quick review     closable" in out


def test_reads_the_configured_file_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "referrals.csv"
    path.write_bytes(csv_bytes([row(claim_amount_usd="1234.5")]))
    monkeypatch.setenv("INVESTIGATOR_REFERRALS_CSV", str(path))

    assert main(["baseline"]) == 0

    out = capsys.readouterr().out
    assert str(path) in out
    assert "Validation issues: none" in out
    assert "Quick review        1  $1,234.50" in out


def test_an_unusable_file_exits_with_the_reason_and_a_hint(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "referrals.csv"
    path.write_bytes(csv_bytes([row(), row()]))

    assert main(["baseline", "--input", str(path)]) == 1
    assert main(["baseline", "--input", str(tmp_path / "absent.csv")]) == 1

    err = capsys.readouterr().err
    assert "case ID C9500 also appears on line 2" in err
    assert "referral file not found" in err
    assert "INVESTIGATOR_REFERRALS_CSV" in err
