"""Pure ranking helpers for hybrid search: thresholds, reciprocal rank fusion and merging the
results of several queries. No database access, so every rule is unit-testable."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

RRF_K = 60
LIST_DEPTH = 10


@dataclass(frozen=True, slots=True)
class Candidate:
    """One passage from a single ranked list, with that list's raw score."""

    passage_id: str
    score: float


@dataclass(frozen=True, slots=True)
class FusedHit:
    passage_id: str
    score: float
    keyword_rank: int | None
    vector_rank: int | None


def qualifying(
    candidates: Iterable[Candidate], minimum: float, depth: int = LIST_DEPTH
) -> list[str]:
    """IDs at or above ``minimum``, best first (ties by ID), cut to ``depth``."""
    ordered = sorted(candidates, key=lambda item: (-item.score, item.passage_id))
    return [item.passage_id for item in ordered if item.score >= minimum][:depth]


def reciprocal_rank_fusion(
    keyword: Sequence[str], vector: Sequence[str], k: int = RRF_K
) -> list[FusedHit]:
    """Add ``1 / (k + rank)`` for each list a passage appears in; ranks start at 1."""
    keyword_ranks = {passage_id: rank for rank, passage_id in enumerate(keyword, start=1)}
    vector_ranks = {passage_id: rank for rank, passage_id in enumerate(vector, start=1)}
    hits = []
    for passage_id in keyword_ranks.keys() | vector_ranks.keys():
        keyword_rank = keyword_ranks.get(passage_id)
        vector_rank = vector_ranks.get(passage_id)
        score = sum(1 / (k + rank) for rank in (keyword_rank, vector_rank) if rank is not None)
        hits.append(FusedHit(passage_id, score, keyword_rank, vector_rank))
    return _best_first(hits)


def merge_queries(per_query: Iterable[Sequence[FusedHit]], limit: int) -> list[FusedHit]:
    """Deduplicate passages across queries, keeping each one's best fused score."""
    best: dict[str, FusedHit] = {}
    for hits in per_query:
        for hit in hits:
            current = best.get(hit.passage_id)
            if current is None or hit.score > current.score:
                best[hit.passage_id] = hit
    return _best_first(best.values())[:limit]


@dataclass(frozen=True, slots=True)
class QueryCandidates:
    """Raw ranked lists for one query; ``vector`` is None when semantic search did not run."""

    keyword: tuple[Candidate, ...]
    vector: tuple[Candidate, ...] | None


def fuse_queries(
    per_query: Sequence[QueryCandidates],
    *,
    min_keyword_rank: float,
    min_cosine_similarity: float,
    limit: int,
    use_keyword: bool = True,
    use_vector: bool = True,
) -> list[FusedHit]:
    """Apply each list's threshold, fuse per query, then merge queries. The ``use_*`` switches
    let the evaluation score keyword-only and semantic-only search from the same candidates."""
    fused = []
    for query in per_query:
        keyword = qualifying(query.keyword, min_keyword_rank) if use_keyword else []
        vector = (
            qualifying(query.vector, min_cosine_similarity)
            if use_vector and query.vector is not None
            else []
        )
        fused.append(reciprocal_rank_fusion(keyword, vector))
    return merge_queries(fused, limit)


def _best_first(hits: Iterable[FusedHit]) -> list[FusedHit]:
    return sorted(hits, key=lambda hit: (-hit.score, hit.passage_id))
