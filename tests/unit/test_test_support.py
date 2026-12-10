from __future__ import annotations

from pathlib import Path

from tests.support import live_tests_enabled, postgres_test_url, supplied_referrals_csv


def test_postgres_url_is_optional() -> None:
    assert postgres_test_url({}) is None
    assert postgres_test_url({"INVESTIGATOR_TEST_DATABASE_URL": " postgresql://x/y "}) == (
        "postgresql://x/y"
    )


def test_supplied_csv_must_exist_on_disk(tmp_path: Path) -> None:
    present = tmp_path / "cases.csv"
    present.write_text("case_id\n", encoding="utf-8")

    assert supplied_referrals_csv({"INVESTIGATOR_REFERRALS_CSV": str(present)}) == present
    assert supplied_referrals_csv({"INVESTIGATOR_REFERRALS_CSV": str(tmp_path / "no.csv")}) is None


def test_live_tests_need_an_explicit_opt_in_and_full_configuration() -> None:
    configured = {"OPENAI_API_KEY": "sk-test", "OPENAI_MODEL": "model-x"}

    assert live_tests_enabled(configured) is False
    assert live_tests_enabled({**configured, "INVESTIGATOR_RUN_LIVE_TESTS": "1"}) is True
    assert live_tests_enabled({"INVESTIGATOR_RUN_LIVE_TESTS": "1"}) is False
