"""Retrieval evaluation: hit@5 for keyword-only, semantic-only and hybrid search, and cosine
cutoff calibration on the tuning split only, so held-out results stay an honest measure."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Self

from pydantic import Field, StringConstraints, model_validator

from investigator.contracts.common import CareSetting, ContractModel
from investigator.contracts.knowledge import (
    MAX_SEARCH_RESULTS,
    KnowledgeId,
    KnowledgeSearchRequest,
    KnowledgeTopic,
    SearchTerms,
)
from investigator.knowledge.fusion import QueryCandidates, fuse_queries

COSINE_GRID = tuple(round(0.10 + step * 0.025, 3) for step in range(25))
# Keyword score = distinct query terms covered + a fraction, so a minimum of N keeps passages
# that share at least N terms with the query.
KEYWORD_GRID = (0.0, 1.0, 2.0)


class Split(StrEnum):
    TUNING = "tuning"
    HELD_OUT = "held_out"


class CaseKind(StrEnum):
    EXACT = "exact"
    PARAPHRASE = "paraphrase"
    UNRELATED = "unrelated"


class SearchMode(StrEnum):
    KEYWORD = "keyword_only"
    SEMANTIC = "semantic_only"
    HYBRID = "hybrid"


class EvalCase(ContractModel):
    case_id: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,31}$")]
    split: Split
    kind: CaseKind
    queries: list[SearchTerms] = Field(min_length=1, max_length=4)
    topics: list[KnowledgeTopic] = Field(default_factory=list)
    care_setting: CareSetting | None = None
    expected: list[KnowledgeId] = Field(default_factory=list)

    @model_validator(mode="after")
    def _expectation_matches_kind(self) -> Self:
        if (self.kind is CaseKind.UNRELATED) == bool(self.expected):
            raise ValueError(f"{self.case_id}: only unrelated cases expect no passages")
        return self

    def request(self) -> KnowledgeSearchRequest:
        return KnowledgeSearchRequest(
            queries=self.queries, topics=self.topics, care_setting=self.care_setting
        )


class EvalSet(ContractModel):
    description: Annotated[str, StringConstraints(min_length=1, max_length=600)]
    cases: list[EvalCase] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_ids(self) -> Self:
        ids = [case.case_id for case in self.cases]
        if len(ids) != len(set(ids)):
            raise ValueError("case IDs must be unique")
        return self


def load_eval_set(path: Path) -> EvalSet:
    return EvalSet.model_validate_json(path.read_text(encoding="utf-8"))


@dataclass(frozen=True, slots=True)
class RankedCase:
    case: EvalCase
    candidates: list[QueryCandidates]


@dataclass(frozen=True, slots=True)
class ModeScore:
    passed: int
    total: int
    misses: tuple[str, ...]

    @property
    def rate(self) -> float:
        return self.passed / self.total if self.total else 0.0


def top_passages(
    ranked: RankedCase, mode: SearchMode, *, min_keyword_rank: float, min_cosine: float
) -> list[str]:
    hits = fuse_queries(
        ranked.candidates,
        min_keyword_rank=min_keyword_rank,
        min_cosine_similarity=min_cosine,
        limit=MAX_SEARCH_RESULTS,
        use_keyword=mode is not SearchMode.SEMANTIC,
        use_vector=mode is not SearchMode.KEYWORD,
    )
    return [hit.passage_id for hit in hits]


def passes(case: EvalCase, top: Sequence[str]) -> bool:
    """A related case passes when any expected passage is in the top five; an unrelated case
    passes only when nothing qualifies."""
    if case.kind is CaseKind.UNRELATED:
        return not top
    return bool(set(case.expected) & set(top))


def score(
    ranked: Sequence[RankedCase],
    mode: SearchMode,
    *,
    min_keyword_rank: float,
    min_cosine: float,
    split: Split | None = None,
) -> ModeScore:
    selected = [item for item in ranked if split is None or item.case.split is split]
    misses = tuple(
        item.case.case_id
        for item in selected
        if not passes(
            item.case,
            top_passages(item, mode, min_keyword_rank=min_keyword_rank, min_cosine=min_cosine),
        )
    )
    return ModeScore(passed=len(selected) - len(misses), total=len(selected), misses=misses)


@dataclass(frozen=True, slots=True)
class Calibration:
    min_keyword_rank: float
    min_cosine: float
    table: list[tuple[float, float, ModeScore]]


def calibrate(
    ranked: Sequence[RankedCase],
    *,
    keyword_grid: Sequence[float] = KEYWORD_GRID,
    cosine_grid: Sequence[float] = COSINE_GRID,
) -> Calibration:
    """Pick both cutoffs for the most hybrid passes on the tuning split. Ties go to the stricter
    setting (more keyword terms, then a higher cosine cutoff), which admits fewer weak matches."""
    table = [
        (
            keyword,
            cosine,
            score(
                ranked,
                SearchMode.HYBRID,
                min_keyword_rank=keyword,
                min_cosine=cosine,
                split=Split.TUNING,
            ),
        )
        for keyword in keyword_grid
        for cosine in cosine_grid
    ]
    keyword, cosine, _ = max(table, key=lambda row: (row[2].passed, row[0], row[1]))
    return Calibration(min_keyword_rank=keyword, min_cosine=cosine, table=table)
