"""Connect to the loaded public-guidance corpus if one is configured. Shared by the API and CLI."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from investigator.knowledge.bundle import BundleError, CorpusFingerprint, load_bundle
from investigator.knowledge.embeddings import query_embedder_for
from investigator.knowledge.postgres import open_postgres_reader
from investigator.knowledge.reader import KnowledgeReader
from investigator.knowledge.settings import DEFAULT_BUNDLE_DIR, KnowledgeSettings


@dataclass(frozen=True, slots=True)
class KnowledgeConnection:
    reader: KnowledgeReader | None
    corpus: CorpusFingerprint | None
    note: str


def connect_knowledge(
    api_key: str | None,
    bundle_dir: Path = DEFAULT_BUNDLE_DIR,
    *,
    max_retries: int = 1,
) -> KnowledgeConnection:
    """The guidance reader, or None with a note saying why guidance is unavailable.
    Opening it does not touch the database; the first search does."""
    database_url = KnowledgeSettings.from_env().database_url
    if database_url is None:
        return KnowledgeConnection(
            None, None, "Public guidance not connected: DATABASE_URL is not set."
        )
    try:
        bundle = load_bundle(bundle_dir)
    except BundleError as exc:
        return KnowledgeConnection(None, None, f"Public guidance not connected: {exc}")
    embedder = query_embedder_for(bundle.fingerprint, api_key, max_retries=max_retries)
    reader = open_postgres_reader(database_url, bundle, embedder=embedder)
    return KnowledgeConnection(
        reader, bundle.fingerprint, f"Public guidance: {bundle.fingerprint.describe()}"
    )
