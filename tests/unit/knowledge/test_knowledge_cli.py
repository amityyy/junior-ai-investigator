from __future__ import annotations

from pathlib import Path

import pytest

from investigator.cli import build_parser, main
from investigator.knowledge.settings import KnowledgeSettings
from tests.unit.knowledge.fakes import FIXTURE_BUNDLE

UNREACHABLE_DB = "postgresql://user:hunter2@127.0.0.1:1/none"


def test_the_knowledge_commands_are_discovered() -> None:
    help_text = build_parser().format_help()

    for command in ("init-knowledge", "embed-knowledge", "search-knowledge", "evaluate-knowledge"):
        assert command in help_text


def test_init_knowledge_needs_a_database_url(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)

    assert main(["init-knowledge", "--bundle", str(FIXTURE_BUNDLE)]) == 1
    assert "Set DATABASE_URL" in capsys.readouterr().err


def test_init_knowledge_lists_bundle_problems_before_touching_the_database(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setenv("DATABASE_URL", UNREACHABLE_DB)

    assert main(["init-knowledge", "--bundle", str(tmp_path)]) == 1
    err = capsys.readouterr().err
    assert "missing manifest.json" in err
    assert "hunter2" not in err


def test_init_knowledge_reports_an_unreachable_database_without_the_password(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATABASE_URL", UNREACHABLE_DB)

    assert main(["init-knowledge", "--bundle", str(FIXTURE_BUNDLE)]) == 1
    err = capsys.readouterr().err
    assert "Knowledge init failed:" in err
    assert "hunter2" not in err


def test_embed_knowledge_needs_an_api_key(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    assert main(["embed-knowledge", "--bundle", str(FIXTURE_BUNDLE)]) == 1
    assert "Set OPENAI_API_KEY" in capsys.readouterr().err


def test_search_knowledge_refuses_case_identifiers(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATABASE_URL", UNREACHABLE_DB)

    assert main(["search-knowledge", "C1050 duplicate", "--bundle", str(FIXTURE_BUNDLE)]) == 2
    assert "generic words" in capsys.readouterr().err


def test_the_database_url_stays_out_of_the_settings_repr() -> None:
    settings = KnowledgeSettings.from_env({"DATABASE_URL": UNREACHABLE_DB})

    assert settings.database_url == UNREACHABLE_DB
    assert "hunter2" not in repr(settings)
