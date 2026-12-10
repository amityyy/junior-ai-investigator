from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from investigator.knowledge.build import record_calibrated_thresholds
from investigator.knowledge.bundle import MANIFEST_FILE, load_bundle
from investigator.knowledge.evaluation import (
    CaseKind,
    EvalCase,
    RankedCase,
    SearchMode,
    Split,
    calibrate,
    load_eval_set,
    passes,
    score,
)
from investigator.knowledge.fusion import Candidate, QueryCandidates
from tests.unit.knowledge.fakes import FIXTURE_BUNDLE, REAL_BUNDLE, copy_bundle

REAL_QUERIES = REAL_BUNDLE / "evaluation" / "queries.json"


def _case(
    case_id: str, kind: CaseKind, expected: list[str], split: Split = Split.TUNING
) -> EvalCase:
    return EvalCase(case_id=case_id, split=split, kind=kind, queries=["terms"], expected=expected)


def _ranked(case: EvalCase, keyword: list[str], vector: list[tuple[str, float]]) -> RankedCase:
    candidates = QueryCandidates(
        keyword=tuple(Candidate(pid, 1.0) for pid in keyword),
        vector=tuple(Candidate(pid, similarity) for pid, similarity in vector),
    )
    return RankedCase(case=case, candidates=[candidates])


def test_an_unrelated_case_passes_only_when_nothing_qualifies() -> None:
    unrelated = _case("u", CaseKind.UNRELATED, [])
    related = _case("r", CaseKind.PARAPHRASE, ["p-a", "p-b"])

    assert passes(unrelated, [])
    assert not passes(unrelated, ["p-a"])
    assert passes(related, ["p-x", "p-b"])
    assert not passes(related, [])


def test_a_paraphrase_missed_by_keywords_is_scored_per_mode() -> None:
    ranked = [
        _ranked(_case("r", CaseKind.PARAPHRASE, ["p-a"]), keyword=["p-z"], vector=[("p-a", 0.6)])
    ]

    def passed(mode: SearchMode) -> int:
        return score(ranked, mode, min_keyword_rank=0.0, min_cosine=0.5).passed

    assert (passed(SearchMode.KEYWORD), passed(SearchMode.SEMANTIC), passed(SearchMode.HYBRID)) == (
        0,
        1,
        1,
    )


def test_calibration_uses_tuning_cases_only_and_prefers_the_higher_cutoff_on_ties() -> None:
    ranked = [
        _ranked(_case("related", CaseKind.PARAPHRASE, ["p-a"]), [], [("p-a", 0.62)]),
        _ranked(_case("unrelated", CaseKind.UNRELATED, []), [], [("p-b", 0.41)]),
        _ranked(
            _case("held-out", CaseKind.PARAPHRASE, ["p-c"], Split.HELD_OUT), [], [("p-c", 0.2)]
        ),
    ]

    result = calibrate(ranked, keyword_grid=[0.0], cosine_grid=[0.3, 0.45, 0.6, 0.7])

    assert (result.min_keyword_rank, result.min_cosine) == (0.0, 0.6)
    assert [(cosine, row.passed, row.total) for _, cosine, row in result.table] == [
        (0.3, 1, 2),
        (0.45, 2, 2),
        (0.6, 2, 2),
        (0.7, 1, 2),
    ]


def test_a_single_shared_word_on_an_unrelated_query_raises_the_keyword_minimum() -> None:
    exact = _case("exact", CaseKind.EXACT, ["p-a"])
    unrelated = _case("unrelated", CaseKind.UNRELATED, [])
    ranked = [
        RankedCase(exact, [QueryCandidates(keyword=(Candidate("p-a", 2.4),), vector=())]),
        RankedCase(unrelated, [QueryCandidates(keyword=(Candidate("p-b", 1.3),), vector=())]),
    ]

    result = calibrate(ranked, keyword_grid=[0.0, 1.0, 2.0, 3.0], cosine_grid=[0.5])

    assert result.min_keyword_rank == 2.0
    assert [(keyword, row.passed) for keyword, _, row in result.table] == [
        (0.0, 1),
        (1.0, 1),
        (2.0, 2),
        (3.0, 1),
    ]


@pytest.mark.parametrize(
    ("kind", "expected"), [(CaseKind.UNRELATED, ["p-a"]), (CaseKind.EXACT, [])]
)
def test_only_unrelated_cases_expect_no_passages(kind: CaseKind, expected: list[str]) -> None:
    with pytest.raises(ValidationError):
        _case("c", kind, expected)


def test_the_real_query_set_covers_both_splits_and_cites_real_passages() -> None:
    eval_set = load_eval_set(REAL_QUERIES)
    passages = {passage.passage_id for passage in load_bundle(REAL_BUNDLE).passages}

    assert len(eval_set.cases) >= 20
    for split in Split:
        kinds = {case.kind for case in eval_set.cases if case.split is split}
        assert kinds == set(CaseKind), split
    assert {pid for case in eval_set.cases for pid in case.expected} <= passages


def test_recording_calibrated_thresholds_changes_the_fingerprint(tmp_path: Path) -> None:
    copy = copy_bundle(FIXTURE_BUNDLE, tmp_path / "bundle")
    before = load_bundle(copy).fingerprint

    after = record_calibrated_thresholds(copy, min_keyword_rank=2.0, min_cosine_similarity=0.425)

    retrieval = json.loads((copy / MANIFEST_FILE).read_text("utf-8"))["retrieval"]
    assert (retrieval["min_keyword_rank"], retrieval["min_cosine_similarity"]) == (2.0, 0.425)
    assert retrieval["calibrated"] is True
    assert after.fingerprint.corpus_sha256 != before.corpus_sha256
