from __future__ import annotations

import json
from pathlib import Path

import pymupdf
import pytest

from investigator.cli import build_parser, main
from investigator.cli.commands.export_openapi import render_openapi
from tests.builders import csv_bytes, row
from tests.support import REPO_ROOT


def test_lists_the_discovered_commands() -> None:
    help_text = build_parser().format_help()

    assert "export-openapi" in help_text
    assert "migrate" in help_text
    assert "baseline" in help_text


def test_a_command_is_required() -> None:
    with pytest.raises(SystemExit) as exit_info:
        main([])

    assert exit_info.value.code == 2


def test_export_writes_and_check_detects_drift(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "openapi.json"

    assert main(["export-openapi", "--output", str(output)]) == 0
    assert main(["export-openapi", "--output", str(output), "--check"]) == 0

    output.write_text("{}\n", encoding="utf-8")
    assert main(["export-openapi", "--output", str(output), "--check"]) == 1
    assert "out of date" in capsys.readouterr().err


def test_openapi_output_ignores_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    baseline = render_openapi()
    monkeypatch.setenv("OPENAI_API_KEY", "sk-should-not-appear")
    monkeypatch.setenv("OPENAI_MODEL", "model-x")

    rendered = render_openapi()

    assert rendered == baseline
    assert "sk-should-not-appear" not in rendered
    assert json.loads(rendered)["openapi"].startswith("3.")


def test_migrate_creates_the_local_database(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    database = tmp_path / ".local" / "state.sqlite3"

    assert main(["migrate", "--database", str(database)]) == 0
    assert database.is_file()
    assert main(["migrate", "--database", str(database)]) == 0
    assert "up to date" in capsys.readouterr().out


def test_committed_contract_matches_the_api() -> None:
    committed = (REPO_ROOT / "contracts" / "openapi.json").read_text(encoding="utf-8")

    assert committed.replace("\r\n", "\n") == render_openapi(), (
        "contracts/openapi.json is stale. Run: python -m investigator export-openapi"
    )


def test_demo_documents_are_marked_synthetic(tmp_path: Path) -> None:
    referrals = tmp_path / "referrals.csv"
    referrals.write_bytes(csv_bytes([row(case_id="C1050", claim_number="CLM-SYN-1")]))

    code = main(["demo-documents", "--input", str(referrals), "--output", str(tmp_path)])

    text = pymupdf.open(tmp_path / "C1050-corrected-invoice.pdf")[0].get_text()
    assert code == 0
    assert text.startswith("SYNTHETIC DEMO DOCUMENT")
    assert "CLM-SYN-1" in text
    assert not (tmp_path / "C1037-attendance-log.pdf").exists()
