from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import openai
import pytest

from investigator.knowledge.build import embed_bundle
from investigator.knowledge.bundle import EMBEDDINGS_FILE, MANIFEST_FILE, load_bundle
from investigator.knowledge.embeddings import (
    EmbeddingUnavailableError,
    OpenAIEmbedder,
    query_embedder_for,
)
from tests.unit.knowledge.fakes import FIXTURE_BUNDLE, FakeEmbedder, copy_bundle


class FakeEmbeddingsApi:
    def __init__(self, *, dimensions: int = 3, error: Exception | None = None) -> None:
        self.requests: list[dict[str, Any]] = []
        self._dimensions = dimensions
        self._error = error

    def create(self, **kwargs: Any) -> SimpleNamespace:
        self.requests.append(kwargs)
        if self._error is not None:
            raise self._error
        items = [
            SimpleNamespace(index=i, embedding=[float(i + 1)] * self._dimensions)
            for i in range(len(kwargs["input"]))
        ]
        return SimpleNamespace(data=list(reversed(items)))


def _embedder(api: FakeEmbeddingsApi, dimensions: int = 3) -> OpenAIEmbedder:
    client = cast(openai.OpenAI, SimpleNamespace(embeddings=api))
    return OpenAIEmbedder(api_key="unused", model="m", dimensions=dimensions, client=client)


def test_vectors_come_back_in_input_order_in_the_requested_space() -> None:
    api = FakeEmbeddingsApi()

    vectors = _embedder(api).embed(["first", "second"])

    assert vectors == [[1.0, 1.0, 1.0], [2.0, 2.0, 2.0]]
    assert api.requests == [{"model": "m", "input": ["first", "second"], "dimensions": 3}]


def test_a_provider_error_becomes_unavailable_without_echoing_its_text() -> None:
    api = FakeEmbeddingsApi(error=openai.OpenAIError("request body: secret terms"))

    with pytest.raises(EmbeddingUnavailableError) as error:
        _embedder(api).embed(["terms"])

    assert str(error.value) == "OpenAIError"


def test_vectors_of_the_wrong_size_are_rejected() -> None:
    with pytest.raises(EmbeddingUnavailableError, match="dimensions"):
        _embedder(FakeEmbeddingsApi(dimensions=2), dimensions=3).embed(["terms"])


def test_queries_are_embedded_only_with_a_key_and_a_corpus_that_has_vectors() -> None:
    embedded = load_bundle(FIXTURE_BUNDLE).fingerprint
    keyword_only = dataclasses.replace(embedded, embedding_model=None, embedding_dimensions=None)

    assert query_embedder_for(embedded, api_key=None) is None
    assert query_embedder_for(keyword_only, api_key="sk-test") is None
    embedder = query_embedder_for(embedded, api_key="sk-test")
    assert embedder is not None
    assert (embedder.model, embedder.dimensions) == (
        embedded.embedding_model,
        embedded.embedding_dimensions,
    )


def test_building_embeddings_reproduces_the_committed_fixture(tmp_path: Path) -> None:
    copy = copy_bundle(FIXTURE_BUNDLE, tmp_path / "bundle")
    (copy / EMBEDDINGS_FILE).unlink()
    manifest = json.loads((copy / MANIFEST_FILE).read_text("utf-8"))
    manifest["embedding"] = None
    (copy / MANIFEST_FILE).write_text(json.dumps(manifest), encoding="utf-8")
    embedder = FakeEmbedder()

    rebuilt = embed_bundle(copy, embedder)

    assert rebuilt.fingerprint == load_bundle(FIXTURE_BUNDLE).fingerprint
    assert embedder.calls[0][0] == "Checking payments\n" + rebuilt.passages[0].text
