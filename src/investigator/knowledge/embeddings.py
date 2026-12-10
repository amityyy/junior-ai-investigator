"""Text embeddings behind a protocol. The OpenAI adapter is the only code that sends text out,
and search only ever passes it generic terms (see ``KnowledgeSearchRequest``)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Protocol

import openai

from investigator.knowledge.bundle import CorpusFingerprint

DEFAULT_EMBEDDING_MODEL = "text-embedding-3-small"
DEFAULT_EMBEDDING_DIMENSIONS = 1536
_BATCH_SIZE = 100


class EmbeddingUnavailableError(RuntimeError):
    """The embedding service could not return usable vectors. Search falls back to keywords."""


class TextEmbedder(Protocol):
    @property
    def model(self) -> str: ...

    @property
    def dimensions(self) -> int: ...

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """One vector per text, in order, or raise ``EmbeddingUnavailableError``."""
        ...


class OpenAIEmbedder:
    def __init__(
        self,
        *,
        api_key: str,
        model: str = DEFAULT_EMBEDDING_MODEL,
        dimensions: int = DEFAULT_EMBEDDING_DIMENSIONS,
        timeout_seconds: float = 10.0,
        max_retries: int = 1,
        client: openai.OpenAI | None = None,
    ) -> None:
        self._model = model
        self._dimensions = dimensions
        self._client = client or openai.OpenAI(
            api_key=api_key, timeout=timeout_seconds, max_retries=max_retries
        )

    @property
    def model(self) -> str:
        return self._model

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), _BATCH_SIZE):
            batch = list(texts[start : start + _BATCH_SIZE])
            try:
                response = self._client.embeddings.create(
                    model=self._model, input=batch, dimensions=self._dimensions
                )
            except openai.OpenAIError as exc:
                # The exception type is enough to diagnose; its text may echo the request.
                raise EmbeddingUnavailableError(type(exc).__name__) from None
            ordered = sorted(response.data, key=lambda item: item.index)
            vectors += [list(item.embedding) for item in ordered]
        check_vectors(vectors, expected_count=len(texts), dimensions=self._dimensions)
        return vectors


def check_vectors(vectors: list[list[float]], *, expected_count: int, dimensions: int) -> None:
    if len(vectors) != expected_count:
        raise EmbeddingUnavailableError(f"expected {expected_count} vectors, got {len(vectors)}")
    for vector in vectors:
        if len(vector) != dimensions:
            raise EmbeddingUnavailableError(f"expected {dimensions} dimensions, got {len(vector)}")
        if not all(math.isfinite(x) for x in vector) or not any(vector):
            raise EmbeddingUnavailableError("received an unusable vector")


def query_embedder_for(
    corpus: CorpusFingerprint, api_key: str | None, *, max_retries: int = 1
) -> TextEmbedder | None:
    """An embedder in the corpus's own embedding space, or None to search by keyword only.
    Batch tools pass more retries; the SDK backs off on rate limits between them."""
    if api_key is None or corpus.embedding_model is None or corpus.embedding_dimensions is None:
        return None
    return OpenAIEmbedder(
        api_key=api_key,
        model=corpus.embedding_model,
        dimensions=corpus.embedding_dimensions,
        max_retries=max_retries,
    )
