"""Public-guidance shapes: passages, knowledge cards and hybrid search results.
Guidance explains how to interpret and check a signal; it is never evidence about a case."""

from __future__ import annotations

import re
from datetime import date
from enum import StrEnum
from typing import Annotated, Self

from pydantic import AfterValidator, Field, HttpUrl, StringConstraints, model_validator

from investigator.contracts.citations import CitationId, public_guidance_citation
from investigator.contracts.common import (
    CareSetting,
    ContractModel,
    ReadResult,
    ReasonCode,
    SourceId,
)

PUBLIC_GUIDANCE_SOURCE_ID = "public_guidance"
MAX_SEARCH_RESULTS = 5

KnowledgeId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{2,95}$")]
"""A passage or card ID such as ``cms-rac-0091-description``; cited as ``K:<id>``."""

Sha256Hex = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
ShortText = Annotated[str, StringConstraints(min_length=1, max_length=200)]
SignalName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]


class KnowledgeTopic(StrEnum):
    """Topic tags used to filter guidance. ``general_investigation`` applies to every topic."""

    DUPLICATE_BILLING = "duplicate_billing"
    SERVICE_OVERLAP = "service_overlap"
    VISIT_FREQUENCY = "visit_frequency"
    PROVIDER_DISTANCE = "provider_distance"
    WEEKEND_BILLING = "weekend_billing"
    PEER_AMOUNT = "peer_amount"
    ROUND_DOLLAR_BILLING = "round_dollar_billing"
    SHARED_CONTACT = "shared_contact"
    POLICY_CHANGE = "policy_change"
    PRIOR_CLAIMS = "prior_claims"
    SERVICES_NOT_PROVIDED = "services_not_provided"
    CAREGIVER_ARRANGEMENT = "caregiver_arrangement"
    FACILITY_STAY = "facility_stay"
    CARE_SETTINGS = "care_settings"
    GENERAL_INVESTIGATION = "general_investigation"


class RetrievalMode(StrEnum):
    HYBRID = "hybrid"
    KEYWORD_ONLY = "keyword_only"


class KnowledgeReasonCode(StrEnum):
    """Why a search was degraded, empty or failed. See ADR 0008."""

    NO_RELEVANT_GUIDANCE = "no_relevant_guidance"
    NO_KEYWORD_MATCH = "no_keyword_match"
    EMBEDDING_NOT_CONFIGURED = "embedding_not_configured"
    CORPUS_WITHOUT_EMBEDDINGS = "corpus_without_embeddings"
    EMBEDDING_FAILED = "embedding_failed"
    KNOWLEDGE_NOT_INITIALIZED = "knowledge_not_initialized"
    CORPUS_MISMATCH = "corpus_mismatch"
    READ_FAILED = "read_failed"


class CardFieldLabel(StrEnum):
    """Where a card statement comes from. Only ``source_backed`` may cite passages."""

    SOURCE_BACKED = "source_backed"
    PROTOTYPE_ASSUMPTION = "prototype_assumption"
    GAP = "gap"


class CardKind(StrEnum):
    SIGNAL = "signal"
    SCHEME = "scheme"


class KnowledgeSource(ContractModel):
    """One approved public document. ``scope`` says what it does not cover."""

    source_id: SourceId
    publisher: ShortText
    title: ShortText
    url: HttpUrl
    scope: Annotated[str, StringConstraints(min_length=1, max_length=400)]
    retrieved_on: date
    content_sha256: Sha256Hex


class KnowledgePassage(ContractModel):
    """A short section quoted from a public source, with where it was found."""

    passage_id: KnowledgeId
    citation_id: CitationId
    source: KnowledgeSource
    locator: ShortText
    heading: ShortText | None = None
    text: Annotated[str, StringConstraints(min_length=1, max_length=2000)]
    topics: list[KnowledgeTopic] = Field(min_length=1, max_length=8)
    # No care settings means the passage applies to every setting.
    care_settings: list[CareSetting] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def _citation_matches(self) -> Self:
        if self.citation_id != public_guidance_citation(self.passage_id):
            raise ValueError(f"citation_id must be K:{self.passage_id}")
        return self


class CardField(ContractModel):
    name: SignalName
    label: CardFieldLabel
    text: Annotated[str, StringConstraints(min_length=1, max_length=600)]
    passage_ids: list[KnowledgeId] = Field(default_factory=list, max_length=6)

    @model_validator(mode="after")
    def _label_matches_citations(self) -> Self:
        if self.label is CardFieldLabel.SOURCE_BACKED and not self.passage_ids:
            raise ValueError(f"source-backed field {self.name!r} must cite a passage")
        if self.label is not CardFieldLabel.SOURCE_BACKED and self.passage_ids:
            raise ValueError(f"{self.label.value} field {self.name!r} must not cite passages")
        return self


class KnowledgeCard(ContractModel):
    """A scannable summary written from passages: one per signal or common scheme."""

    card_id: KnowledgeId
    kind: CardKind
    title: ShortText
    signals: list[SignalName] = Field(min_length=1, max_length=10)
    topics: list[KnowledgeTopic] = Field(min_length=1, max_length=8)
    fields: list[CardField] = Field(min_length=1, max_length=10)

    @model_validator(mode="after")
    def _unique_fields(self) -> Self:
        names = [item.name for item in self.fields]
        if len(names) != len(set(names)):
            raise ValueError(f"card {self.card_id} repeats a field name")
        if self.kind is CardKind.SIGNAL and len(self.signals) != 1:
            raise ValueError(f"signal card {self.card_id} must describe exactly one signal")
        return self

    def passage_ids(self) -> set[str]:
        return {pid for item in self.fields for pid in item.passage_ids}


# Words only, so case IDs, claim numbers and case values never reach the embedding service.
_DIGIT = re.compile(r"\d")


def _generic_terms(value: str) -> str:
    if _DIGIT.search(value):
        raise ValueError("search terms must be generic words: no case IDs, claim numbers or values")
    if not re.search(r"[A-Za-z]{2,}", value):
        raise ValueError("search terms must contain at least one word")
    return value


SearchTerms = Annotated[
    str, StringConstraints(min_length=2, max_length=200), AfterValidator(_generic_terms)
]


class KnowledgeSearchRequest(ContractModel):
    """Several generic queries searched together, e.g. a concern and a legitimate alternative."""

    queries: list[SearchTerms] = Field(min_length=1, max_length=4)
    topics: list[KnowledgeTopic] = Field(default_factory=list, max_length=8)
    care_setting: CareSetting | None = None
    limit: Annotated[int, Field(ge=1, le=MAX_SEARCH_RESULTS)] = MAX_SEARCH_RESULTS


class KnowledgePassageHit(ContractModel):
    """A retrieved passage with its fused score and the cards that cite it."""

    passage: KnowledgePassage
    score: Annotated[float, Field(gt=0)]
    keyword_rank: Annotated[int, Field(ge=1)] | None = None
    vector_rank: Annotated[int, Field(ge=1)] | None = None
    card_ids: list[KnowledgeId] = Field(default_factory=list)

    @model_validator(mode="after")
    def _ranked_somewhere(self) -> Self:
        if self.keyword_rank is None and self.vector_rank is None:
            raise ValueError("a hit must come from the keyword or the vector list")
        return self


class KnowledgeSearchResult(ContractModel):
    """Qualifying passages. ``keyword_only`` names why semantic search did not run."""

    mode: RetrievalMode
    bundle_version: ShortText
    passages: list[KnowledgePassageHit] = Field(min_length=1, max_length=MAX_SEARCH_RESULTS)
    degraded_reason: ReasonCode | None = None

    @model_validator(mode="after")
    def _mode_rules(self) -> Self:
        if self.mode is RetrievalMode.HYBRID and self.degraded_reason is not None:
            raise ValueError("a hybrid result is not degraded")
        if self.mode is RetrievalMode.KEYWORD_ONLY:
            if self.degraded_reason is None:
                raise ValueError("a keyword-only result must say why semantic search did not run")
            if any(hit.vector_rank is not None for hit in self.passages):
                raise ValueError("a keyword-only result cannot contain vector ranks")
        ids = [hit.passage.passage_id for hit in self.passages]
        if len(ids) != len(set(ids)):
            raise ValueError("passages must be unique")
        return self


class KnowledgeSearchRead(ReadResult[KnowledgeSearchResult]):
    """``available``, ``empty`` when nothing qualified, or ``error`` when retrieval failed."""


class KnowledgePassageRead(ReadResult[KnowledgePassage]):
    """One passage resolved by ID, for opening a ``K`` citation."""


class KnowledgeCardsRead(ReadResult[list[KnowledgeCard]]):
    """Every card in the loaded corpus."""
