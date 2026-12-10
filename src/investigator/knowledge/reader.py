"""The ``KnowledgeReader`` interface and the rules that turn a search outcome into a ReadResult.
Callers only see this interface, so a company search service can replace PostgreSQL later."""

from __future__ import annotations

from typing import Protocol

from investigator.contracts.common import SourceStatus
from investigator.contracts.knowledge import (
    PUBLIC_GUIDANCE_SOURCE_ID,
    KnowledgeCardsRead,
    KnowledgePassageHit,
    KnowledgePassageRead,
    KnowledgeReasonCode,
    KnowledgeSearchRead,
    KnowledgeSearchRequest,
    KnowledgeSearchResult,
    RetrievalMode,
)


class KnowledgeReader(Protocol):
    def search(self, request: KnowledgeSearchRequest) -> KnowledgeSearchRead:
        """Public passages for generic terms. Never returns facts about a particular claim."""
        ...

    def get_passage(self, passage_id: str) -> KnowledgePassageRead: ...

    def list_cards(self) -> KnowledgeCardsRead: ...


def search_outcome(
    hits: list[KnowledgePassageHit],
    *,
    bundle_version: str,
    semantic_skipped: KnowledgeReasonCode | None,
) -> KnowledgeSearchRead:
    """``semantic_skipped`` is None when vector search ran, else why it did not."""
    if hits:
        result = KnowledgeSearchResult(
            mode=RetrievalMode.HYBRID if semantic_skipped is None else RetrievalMode.KEYWORD_ONLY,
            bundle_version=bundle_version,
            passages=hits,
            degraded_reason=semantic_skipped,
        )
        return KnowledgeSearchRead(
            status=SourceStatus.AVAILABLE, source_id=PUBLIC_GUIDANCE_SOURCE_ID, data=result
        )
    if semantic_skipped is None:
        return search_failure(KnowledgeReasonCode.NO_RELEVANT_GUIDANCE, status=SourceStatus.EMPTY)
    # Without vectors, an empty keyword list cannot show that no relevant guidance exists.
    if semantic_skipped is KnowledgeReasonCode.EMBEDDING_FAILED:
        return search_failure(KnowledgeReasonCode.EMBEDDING_FAILED)
    return search_failure(KnowledgeReasonCode.NO_KEYWORD_MATCH, status=SourceStatus.EMPTY)


def search_failure(
    reason: KnowledgeReasonCode, *, status: SourceStatus = SourceStatus.ERROR
) -> KnowledgeSearchRead:
    return KnowledgeSearchRead(
        status=status, source_id=PUBLIC_GUIDANCE_SOURCE_ID, reason_code=reason
    )
