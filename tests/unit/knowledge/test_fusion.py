from __future__ import annotations

import pytest

from investigator.knowledge.fusion import (
    LIST_DEPTH,
    RRF_K,
    Candidate,
    FusedHit,
    merge_queries,
    qualifying,
    reciprocal_rank_fusion,
)


def test_a_passage_in_both_lists_adds_both_reciprocal_ranks() -> None:
    fused = reciprocal_rank_fusion(keyword=["a", "b"], vector=["b", "c"])

    scores = {hit.passage_id: hit.score for hit in fused}
    assert scores["b"] == pytest.approx(1 / (RRF_K + 2) + 1 / (RRF_K + 1))
    assert scores["a"] == pytest.approx(1 / (RRF_K + 1))
    assert scores["c"] == pytest.approx(1 / (RRF_K + 2))
    assert [hit.passage_id for hit in fused] == ["b", "a", "c"]


def test_fused_hits_keep_each_lists_rank_and_break_ties_by_id() -> None:
    fused = reciprocal_rank_fusion(keyword=["z"], vector=["y"])

    assert fused == [
        FusedHit("y", 1 / (RRF_K + 1), keyword_rank=None, vector_rank=1),
        FusedHit("z", 1 / (RRF_K + 1), keyword_rank=1, vector_rank=None),
    ]


def test_a_score_equal_to_the_threshold_qualifies_and_lower_ones_do_not() -> None:
    candidates = [Candidate("low", 0.49), Candidate("edge", 0.5), Candidate("high", 0.9)]

    assert qualifying(candidates, minimum=0.5) == ["high", "edge"]


def test_each_list_is_cut_to_the_top_ten_before_fusion() -> None:
    candidates = [Candidate(f"p{i:02d}", 1 - i / 100) for i in range(15)]

    kept = qualifying(candidates, minimum=0.0)

    assert len(kept) == LIST_DEPTH
    assert kept[0] == "p00"
    assert kept[-1] == "p09"


def test_merging_queries_keeps_each_passages_best_score_and_the_limit() -> None:
    concern = reciprocal_rank_fusion(keyword=["shared", "concern"], vector=["shared"])
    alternative = reciprocal_rank_fusion(keyword=["alt", "shared"], vector=[])

    merged = merge_queries([concern, alternative], limit=2)

    assert [hit.passage_id for hit in merged] == ["shared", "alt"]
    assert merged[0] == next(hit for hit in concern if hit.passage_id == "shared")
    assert len(merge_queries([concern, alternative], limit=5)) == 3
