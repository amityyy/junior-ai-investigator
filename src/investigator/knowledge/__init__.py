"""Public guidance knowledge base: bundle loading, PostgreSQL storage and hybrid retrieval.
Indexes approved public sources only; case data and uploads never enter it."""

from investigator.knowledge.bundle import (
    BundleError,
    CorpusFingerprint,
    KnowledgeBundle,
    RetrievalThresholds,
    load_bundle,
)
from investigator.knowledge.embeddings import (
    EmbeddingUnavailableError,
    OpenAIEmbedder,
    TextEmbedder,
    query_embedder_for,
)
from investigator.knowledge.postgres import (
    DEFAULT_SCHEMA,
    KnowledgeSchemaError,
    LoadSummary,
    PostgresKnowledgeReader,
    initialize_knowledge,
    open_postgres_reader,
)
from investigator.knowledge.reader import KnowledgeReader

__all__ = [
    "DEFAULT_SCHEMA",
    "BundleError",
    "CorpusFingerprint",
    "EmbeddingUnavailableError",
    "KnowledgeBundle",
    "KnowledgeReader",
    "KnowledgeSchemaError",
    "LoadSummary",
    "OpenAIEmbedder",
    "PostgresKnowledgeReader",
    "RetrievalThresholds",
    "TextEmbedder",
    "initialize_knowledge",
    "load_bundle",
    "open_postgres_reader",
    "query_embedder_for",
]
