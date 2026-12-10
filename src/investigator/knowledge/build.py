"""Build a bundle's precomputed passage embeddings. This is the only step that needs a model key;
loading the finished bundle into PostgreSQL does not."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from investigator.knowledge.bundle import (
    EMBEDDINGS_FILE,
    MANIFEST_FILE,
    PASSAGES_FILE,
    BundleManifest,
    BundlePassage,
    EmbeddingInfo,
    EmbeddingsFile,
    KnowledgeBundle,
    PassageVector,
    load_bundle,
)
from investigator.knowledge.embeddings import TextEmbedder


def passage_embedding_text(passage: BundlePassage) -> str:
    """Embed the heading with the text so short passages keep their context."""
    return f"{passage.heading}\n{passage.text}" if passage.heading else passage.text


def embed_bundle(directory: Path, embedder: TextEmbedder) -> KnowledgeBundle:
    """Embed every passage, write ``embeddings.json``, record the model in the manifest and
    return the reloaded, fully validated bundle."""
    manifest_path = directory / MANIFEST_FILE
    manifest = TypeAdapter(BundleManifest).validate_json(manifest_path.read_text("utf-8"))
    passages = TypeAdapter(list[BundlePassage]).validate_json(
        (directory / PASSAGES_FILE).read_text("utf-8")
    )
    vectors = embedder.embed([passage_embedding_text(p) for p in passages])
    embeddings = EmbeddingsFile(
        model=embedder.model,
        dimensions=embedder.dimensions,
        vectors=[
            PassageVector(passage_id=p.passage_id, content_sha256=p.content_sha256, vector=v)
            for p, v in zip(passages, vectors, strict=True)
        ],
    )
    updated = manifest.model_copy(
        update={"embedding": EmbeddingInfo(model=embedder.model, dimensions=embedder.dimensions)}
    )
    _write_json(directory / EMBEDDINGS_FILE, embeddings.model_dump(mode="json"), indent=None)
    _write_json(manifest_path, updated.model_dump(mode="json"), indent=2)
    return load_bundle(directory)


def record_calibrated_thresholds(
    directory: Path, *, min_keyword_rank: float, min_cosine_similarity: float
) -> KnowledgeBundle:
    """Store cutoffs chosen on the tuning split. This changes the corpus fingerprint."""
    manifest_path = directory / MANIFEST_FILE
    manifest = TypeAdapter(BundleManifest).validate_json(manifest_path.read_text("utf-8"))
    retrieval = manifest.retrieval.model_copy(
        update={
            "min_keyword_rank": min_keyword_rank,
            "min_cosine_similarity": min_cosine_similarity,
            "calibrated": True,
        }
    )
    updated = manifest.model_copy(update={"retrieval": retrieval})
    _write_json(manifest_path, updated.model_dump(mode="json"), indent=2)
    return load_bundle(directory)


def _write_json(path: Path, data: Any, *, indent: int | None) -> None:
    text = json.dumps(data, indent=indent, ensure_ascii=False)
    path.write_text(text + "\n", encoding="utf-8", newline="\n")
