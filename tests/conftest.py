"""Shared fixtures. External resources (PostgreSQL, the supplied CSV, a live model) skip with a
reason when absent, so plain ``pytest`` passes on a fresh clone; see CONTRIBUTING.md."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from investigator.api.factory import create_app
from investigator.config import Settings
from tests.support import (
    EventLog,
    FixtureAssessmentReader,
    live_tests_enabled,
    postgres_test_url,
    supplied_referrals_csv,
)


@pytest.fixture(autouse=True)
def log_events() -> Iterator[EventLog]:
    """Every test captures structured events; any test that logs a badly named event or a
    field the helper had to drop fails, so each exercised call site is checked."""
    logger = logging.getLogger("investigator")
    handler = EventLog()
    previous = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        yield handler
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous)
    assert not handler.problems(), handler.problems()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(sqlite_path=tmp_path / "test.sqlite3", frontend_dist=tmp_path / "no-dist")


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    """The app as PR #1 ships it: no assessment batch and no live AI."""
    with TestClient(create_app(settings)) as test_client:
        yield test_client


@pytest.fixture
def fixture_client(settings: Settings) -> Iterator[TestClient]:
    """The app wired to the fixture reader, to exercise successful queue and case responses."""
    app = create_app(settings, assessment_reader=FixtureAssessmentReader())
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(name="postgres_url")
def postgres_url_fixture() -> str:
    url = postgres_test_url()
    if url is None:
        pytest.skip("set INVESTIGATOR_TEST_DATABASE_URL to run PostgreSQL integration tests")
    return url


@pytest.fixture(name="supplied_referrals_csv")
def supplied_referrals_csv_fixture() -> Path:
    path = supplied_referrals_csv()
    if path is None:
        pytest.skip(
            "the supplied referral CSV is not in this checkout; set INVESTIGATOR_REFERRALS_CSV"
        )
    return path


@pytest.fixture(name="live_model")
def live_model_fixture() -> None:
    if not live_tests_enabled():
        pytest.skip("set INVESTIGATOR_RUN_LIVE_TESTS=1, OPENAI_API_KEY and OPENAI_MODEL")
