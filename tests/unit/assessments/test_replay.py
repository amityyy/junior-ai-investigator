from __future__ import annotations

from pathlib import Path

import pytest

from investigator.assessments.replay import (
    ReplayError,
    check_replay,
    load_replay,
    read_replay,
    write_replay,
)
from investigator.assessments.store import AssessmentStore
from investigator.contracts.assessments import BatchProvenance
from investigator.referrals import load_referral_csv
from investigator.rules import evaluate_batch
from investigator.storage.sqlite import migrate
from tests.builders import batch_of, row
from tests.support import EDGE_CASES_CSV
from tests.unit.assessments.conftest import make_triage
from tests.unit.assessments.fakes import FakeModel, model_error


@pytest.fixture
def store(tmp_path: Path) -> AssessmentStore:
    path = tmp_path / "state.sqlite3"
    migrate(path)
    return AssessmentStore(path)


def test_a_complete_replay_loads_as_the_current_batch(
    tmp_path: Path, store: AssessmentStore
) -> None:
    referrals = load_referral_csv(EDGE_CASES_CSV)
    batch = make_triage(FakeModel(model_error())).run(evaluate_batch(referrals))
    path = write_replay(tmp_path / "replay.json", batch.info, list(batch.records))

    info = load_replay(path, referrals, store, corpus=None)

    current = store.current_batch()
    assert current is not None
    assert info.provenance is BatchProvenance.REPLAY
    assert current.info == info
    assert len(store.current_records(info.batch_id)) == 19
    # Loading the same replay twice replaces it rather than duplicating it.
    load_replay(path, referrals, store, corpus=None)
    assert len(store.current_records(info.batch_id)) == 19


def test_refuses_an_incomplete_or_out_of_date_replay(tmp_path: Path) -> None:
    referrals = load_referral_csv(EDGE_CASES_CSV)
    batch = make_triage(FakeModel(model_error())).run(
        evaluate_batch(referrals), case_ids=["C9001", "C9002"]
    )
    replay = read_replay(write_replay(tmp_path / "r.json", batch.info, list(batch.records)))

    issues = check_replay(replay, referrals, corpus=None)
    other_data = check_replay(replay, batch_of(row(case_id="C9001"), row(case_id="C9002")), None)

    assert any("no draft for 17 case(s)" in issue for issue in issues)
    assert any("out of date: referral data changed" in issue for issue in other_data)


def test_a_missing_replay_explains_how_to_regenerate(
    tmp_path: Path, store: AssessmentStore
) -> None:
    with pytest.raises(ReplayError, match="python -m investigator assess --export"):
        load_replay(tmp_path / "absent.json", load_referral_csv(EDGE_CASES_CSV), store, corpus=None)
