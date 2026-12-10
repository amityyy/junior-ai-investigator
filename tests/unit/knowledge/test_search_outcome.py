from __future__ import annotations

import pytest
from pydantic import ValidationError

from investigator import rules
from investigator.contracts.common import CareSetting, SourceStatus
from investigator.contracts.knowledge import (
    KnowledgePassage,
    KnowledgePassageHit,
    KnowledgeReasonCode,
    KnowledgeSearchRequest,
    KnowledgeSearchResult,
    RetrievalMode,
)
from investigator.knowledge.bundle import KnowledgeBundle
from investigator.knowledge.postgres import (
    PostgresKnowledgeReader,
    connection_factory,
    keyword_terms,
)
from investigator.knowledge.reader import search_outcome
from investigator.rules.cutoffs import CARE_SETTINGS, care_setting_for
from tests.unit.knowledge.fakes import FakeEmbedder

Reason = KnowledgeReasonCode


def _hit(bundle: KnowledgeBundle, *, vector_rank: int | None = None) -> KnowledgePassageHit:
    source = bundle.manifest.sources[0]
    passage = bundle.passages[0]
    return KnowledgePassageHit(
        passage=KnowledgePassage(
            passage_id=passage.passage_id,
            citation_id=f"K:{passage.passage_id}",
            source=source,
            locator=passage.locator,
            text=passage.text,
            topics=passage.topics,
        ),
        score=1 / 61,
        keyword_rank=1,
        vector_rank=vector_rank,
    )


def test_hits_with_vectors_are_a_hybrid_result(fixture_bundle: KnowledgeBundle) -> None:
    read = search_outcome(
        [_hit(fixture_bundle, vector_rank=1)], bundle_version="fixture-1", semantic_skipped=None
    )

    assert read.status is SourceStatus.AVAILABLE
    assert read.data is not None
    assert read.data.mode is RetrievalMode.HYBRID
    assert read.data.passages[0].passage.citation_id == "K:fx-duplicate-payment"


@pytest.mark.parametrize(
    "reason",
    [Reason.EMBEDDING_FAILED, Reason.EMBEDDING_NOT_CONFIGURED, Reason.CORPUS_WITHOUT_EMBEDDINGS],
)
def test_keyword_hits_without_vectors_say_why_they_are_keyword_only(
    fixture_bundle: KnowledgeBundle, reason: KnowledgeReasonCode
) -> None:
    read = search_outcome(
        [_hit(fixture_bundle)], bundle_version="fixture-1", semantic_skipped=reason
    )

    assert read.status is SourceStatus.AVAILABLE
    assert read.data is not None
    assert (read.data.mode, read.data.degraded_reason) == (RetrievalMode.KEYWORD_ONLY, reason)


@pytest.mark.parametrize(
    ("semantic_skipped", "status", "reason"),
    [
        (None, SourceStatus.EMPTY, Reason.NO_RELEVANT_GUIDANCE),
        (Reason.EMBEDDING_FAILED, SourceStatus.ERROR, Reason.EMBEDDING_FAILED),
        (Reason.EMBEDDING_NOT_CONFIGURED, SourceStatus.EMPTY, Reason.NO_KEYWORD_MATCH),
        (Reason.CORPUS_WITHOUT_EMBEDDINGS, SourceStatus.EMPTY, Reason.NO_KEYWORD_MATCH),
    ],
)
def test_no_hits_is_empty_unless_a_failed_embedding_hid_the_answer(
    semantic_skipped: KnowledgeReasonCode | None, status: SourceStatus, reason: str
) -> None:
    read = search_outcome([], bundle_version="fixture-1", semantic_skipped=semantic_skipped)

    assert (read.status, read.reason_code, read.data) == (status, reason, None)


def test_a_keyword_only_result_cannot_carry_vector_ranks(fixture_bundle: KnowledgeBundle) -> None:
    with pytest.raises(ValidationError, match="cannot contain vector ranks"):
        KnowledgeSearchResult(
            mode=RetrievalMode.KEYWORD_ONLY,
            bundle_version="fixture-1",
            passages=[_hit(fixture_bundle, vector_rank=1)],
            degraded_reason=Reason.EMBEDDING_FAILED,
        )


@pytest.mark.parametrize(
    "query", ["C1050 duplicate", "claim LTC-2034786", "distance of 236 miles", "12345", "   "]
)
def test_search_terms_must_be_generic_words(query: str) -> None:
    with pytest.raises(ValidationError):
        KnowledgeSearchRequest(queries=[query])


def test_a_search_asks_for_at_most_five_passages() -> None:
    with pytest.raises(ValidationError):
        KnowledgeSearchRequest(queries=["duplicate payment"], limit=6)


@pytest.mark.parametrize("care_type", sorted(CARE_SETTINGS))
def test_the_rules_care_setting_filters_knowledge_search_directly(care_type: str) -> None:
    setting = care_setting_for(care_type)

    request = KnowledgeSearchRequest(queries=["weekend billing"], care_setting=setting)

    assert request.care_setting is setting
    assert rules.CareSetting is CareSetting


def test_keyword_terms_are_ored_deduplicated_and_free_of_operators() -> None:
    assert keyword_terms("Duplicate OR duplicate payment-reversal") == (
        "duplicate or payment or reversal"
    )
    assert keyword_terms("!!") == ""


def test_an_unreachable_database_is_a_read_error_not_an_empty_result(
    fixture_bundle: KnowledgeBundle,
) -> None:
    embedder = FakeEmbedder()
    reader = PostgresKnowledgeReader(
        connection_factory("postgresql://nobody@127.0.0.1:1/none", connect_timeout_seconds=1),
        corpus=fixture_bundle.fingerprint,
        thresholds=fixture_bundle.manifest.retrieval,
        embedder=embedder,
    )

    read = reader.search(KnowledgeSearchRequest(queries=["duplicate payment"]))

    assert (read.status, read.reason_code) == (SourceStatus.ERROR, Reason.READ_FAILED)
    assert embedder.calls == [], "nothing is sent for embedding when storage is down"
    assert reader.list_cards().status is SourceStatus.ERROR
    assert reader.get_passage("fx-duplicate-payment").status is SourceStatus.ERROR


def test_the_query_embedder_must_share_the_corpus_embedding_space(
    fixture_bundle: KnowledgeBundle,
) -> None:
    class OtherModel(FakeEmbedder):
        model = "another-model"

    with pytest.raises(ValueError, match="embedding model"):
        PostgresKnowledgeReader(
            connection_factory("postgresql://unused"),
            corpus=fixture_bundle.fingerprint,
            thresholds=fixture_bundle.manifest.retrieval,
            embedder=OtherModel(),
        )
