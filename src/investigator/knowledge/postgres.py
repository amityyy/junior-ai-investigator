"""PostgreSQL + pgvector storage for public guidance: idempotent init from a bundle, and hybrid
search (full-text plus exact cosine distance) fused with reciprocal rank fusion."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from importlib import resources
from typing import Any

import psycopg
from pgvector import Vector
from pgvector.psycopg import register_vector
from psycopg import sql
from psycopg.rows import dict_row

from investigator.contracts.citations import public_guidance_citation
from investigator.contracts.common import KnownReasonCode, SourceStatus
from investigator.contracts.knowledge import (
    PUBLIC_GUIDANCE_SOURCE_ID,
    KnowledgeCard,
    KnowledgeCardsRead,
    KnowledgePassage,
    KnowledgePassageHit,
    KnowledgePassageRead,
    KnowledgeReasonCode,
    KnowledgeSearchRead,
    KnowledgeSearchRequest,
    KnowledgeSource,
    KnowledgeTopic,
)
from investigator.knowledge.bundle import (
    CorpusFingerprint,
    KnowledgeBundle,
    RetrievalThresholds,
)
from investigator.knowledge.embeddings import (
    EmbeddingUnavailableError,
    TextEmbedder,
    check_vectors,
)
from investigator.knowledge.fusion import (
    LIST_DEPTH,
    Candidate,
    FusedHit,
    QueryCandidates,
    fuse_queries,
)
from investigator.knowledge.reader import search_failure, search_outcome

SCHEMA_VERSION = 1
DEFAULT_SCHEMA = "knowledge"

Connection = psycopg.Connection[Any]
ConnectionFactory = Callable[[], Connection]

logger = logging.getLogger("investigator.knowledge")

_SCHEMA_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
_WORD = re.compile(r"[a-z]+")

# A passage qualifies when it shares a requested topic or is general guidance, and when it
# applies to the requested care setting or to every setting (no setting tags).
_FILTERS = sql.SQL("""
    AND (cardinality(%(topics)s::text[]) = 0
         OR p.topics && %(topics)s::text[]
         OR %(general)s = ANY(p.topics))
    AND (%(care_setting)s::text IS NULL
         OR cardinality(p.care_settings) = 0
         OR %(care_setting)s::text = ANY(p.care_settings))
""")


class KnowledgeSchemaError(RuntimeError):
    """The database holds an incompatible knowledge schema version."""


class KnowledgeUnavailableError(RuntimeError):
    """The corpus cannot be searched: not initialized, or not the expected corpus."""

    def __init__(self, reason: KnowledgeReasonCode) -> None:
        self.reason = reason
        super().__init__(reason.value)


@dataclass(frozen=True, slots=True)
class LoadSummary:
    fingerprint: CorpusFingerprint
    sources: int
    passages: int
    cards: int
    embedded_passages: int


def connection_factory(
    database_url: str, *, connect_timeout_seconds: int = 5, statement_timeout_ms: int = 5000
) -> ConnectionFactory:
    def connect() -> Connection:
        return psycopg.connect(
            database_url,
            autocommit=True,
            connect_timeout=connect_timeout_seconds,
            options=f"-c statement_timeout={statement_timeout_ms}",
        )

    return connect


def initialize_knowledge(
    connect: ConnectionFactory, bundle: KnowledgeBundle, *, schema: str = DEFAULT_SCHEMA
) -> LoadSummary:
    """Apply the DDL if needed and replace the corpus with ``bundle``. Safe to rerun."""
    _check_schema_name(schema)
    with connect() as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        register_vector(conn)
        with conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", [f"knowledge:{schema}"])
            _check_existing_version(conn, schema)
            conn.execute(_ddl(schema))
            _replace_corpus(conn, schema, bundle)
    return LoadSummary(
        fingerprint=bundle.fingerprint,
        sources=len(bundle.manifest.sources),
        passages=len(bundle.passages),
        cards=len(bundle.cards),
        embedded_passages=len(bundle.vectors),
    )


class PostgresKnowledgeReader:
    """Searches one loaded corpus and refuses to serve a different one."""

    def __init__(
        self,
        connect: ConnectionFactory,
        *,
        corpus: CorpusFingerprint,
        thresholds: RetrievalThresholds,
        embedder: TextEmbedder | None,
        schema: str = DEFAULT_SCHEMA,
    ) -> None:
        _check_schema_name(schema)
        if embedder is not None and (embedder.model, embedder.dimensions) != (
            corpus.embedding_model,
            corpus.embedding_dimensions,
        ):
            raise ValueError("the query embedder must use the corpus's embedding model")
        self._connect = connect
        self._corpus = corpus
        self._thresholds = thresholds
        self._embedder = embedder
        self._schema = schema

    def search(self, request: KnowledgeSearchRequest) -> KnowledgeSearchRead:
        try:
            with self._connect() as conn:
                problem = self._check_corpus(conn)
                if problem is not None:
                    return search_failure(problem)
                semantic_skipped, per_query = self._rank(conn, request)
                fused = fuse_queries(
                    per_query,
                    min_keyword_rank=self._thresholds.min_keyword_rank,
                    min_cosine_similarity=self._thresholds.min_cosine_similarity,
                    limit=request.limit,
                )
                hits = self._hydrate(conn, fused)
        except psycopg.Error as exc:
            logger.warning("knowledge search failed: %s", type(exc).__name__)
            return search_failure(KnowledgeReasonCode.READ_FAILED)
        result = search_outcome(
            hits, bundle_version=self._corpus.bundle_version, semantic_skipped=semantic_skipped
        )
        logger.info(
            "knowledge search: status=%s mode=%s passages=%d",
            result.status.value,
            result.data.mode.value if result.data else result.reason_code,
            len(hits),
        )
        return result

    def rank_candidates(
        self, request: KnowledgeSearchRequest
    ) -> tuple[KnowledgeReasonCode | None, list[QueryCandidates]]:
        """Unthresholded ranked lists per query, for evaluation and calibration. Raises
        ``KnowledgeUnavailableError`` or ``psycopg.Error`` instead of returning a status."""
        with self._connect() as conn:
            problem = self._check_corpus(conn)
            if problem is not None:
                raise KnowledgeUnavailableError(problem)
            return self._rank(conn, request)

    def _rank(
        self, conn: Connection, request: KnowledgeSearchRequest
    ) -> tuple[KnowledgeReasonCode | None, list[QueryCandidates]]:
        semantic_skipped, query_vectors = self._embed(request.queries)
        if query_vectors is not None:
            register_vector(conn)
        per_query = []
        for index, text in enumerate(request.queries):
            vector = (
                tuple(self._vector_candidates(conn, query_vectors[index], request))
                if query_vectors is not None
                else None
            )
            keyword = tuple(self._keyword_candidates(conn, text, request))
            per_query.append(QueryCandidates(keyword=keyword, vector=vector))
        return semantic_skipped, per_query

    def get_passage(self, passage_id: str) -> KnowledgePassageRead:
        try:
            with self._connect() as conn:
                problem = self._check_corpus(conn)
                if problem is not None:
                    return _passage_read(SourceStatus.ERROR, problem)
                rows = self._passage_rows(conn, [passage_id])
        except psycopg.Error as exc:
            logger.warning("knowledge passage read failed: %s", type(exc).__name__)
            return _passage_read(SourceStatus.ERROR, KnowledgeReasonCode.READ_FAILED)
        if not rows:
            return _passage_read(SourceStatus.EMPTY, KnownReasonCode.NO_RECORDS)
        return KnowledgePassageRead(
            status=SourceStatus.AVAILABLE,
            source_id=PUBLIC_GUIDANCE_SOURCE_ID,
            data=_passage_from_row(rows[0]),
        )

    def list_cards(self) -> KnowledgeCardsRead:
        query = sql.SQL("SELECT body FROM {}.cards ORDER BY card_id").format(
            sql.Identifier(self._schema)
        )
        try:
            with self._connect() as conn:
                problem = self._check_corpus(conn)
                if problem is not None:
                    return KnowledgeCardsRead(
                        status=SourceStatus.ERROR,
                        source_id=PUBLIC_GUIDANCE_SOURCE_ID,
                        reason_code=problem,
                    )
                bodies = [row[0] for row in conn.execute(query).fetchall()]
        except psycopg.Error as exc:
            logger.warning("knowledge card read failed: %s", type(exc).__name__)
            return KnowledgeCardsRead(
                status=SourceStatus.ERROR,
                source_id=PUBLIC_GUIDANCE_SOURCE_ID,
                reason_code=KnowledgeReasonCode.READ_FAILED,
            )
        return KnowledgeCardsRead(
            status=SourceStatus.AVAILABLE,
            source_id=PUBLIC_GUIDANCE_SOURCE_ID,
            data=[KnowledgeCard.model_validate(body) for body in bodies],
        )

    def _check_corpus(self, conn: Connection) -> KnowledgeReasonCode | None:
        query = sql.SQL(
            "SELECT schema_version, bundle_version, corpus_sha256, embedding_model,"
            " embedding_dimensions FROM {}.corpus_meta"
        ).format(sql.Identifier(self._schema))
        try:
            row = conn.execute(query).fetchone()
        except psycopg.errors.UndefinedTable:
            return KnowledgeReasonCode.KNOWLEDGE_NOT_INITIALIZED
        if row is None:
            return KnowledgeReasonCode.KNOWLEDGE_NOT_INITIALIZED
        version, *loaded = row
        if version != SCHEMA_VERSION or CorpusFingerprint(*loaded) != self._corpus:
            logger.warning("knowledge corpus mismatch: expected %s", self._corpus.describe())
            return KnowledgeReasonCode.CORPUS_MISMATCH
        return None

    def _embed(
        self, queries: Sequence[str]
    ) -> tuple[KnowledgeReasonCode | None, list[list[float]] | None]:
        if self._corpus.embedding_model is None:
            return KnowledgeReasonCode.CORPUS_WITHOUT_EMBEDDINGS, None
        if self._embedder is None:
            return KnowledgeReasonCode.EMBEDDING_NOT_CONFIGURED, None
        try:
            vectors = self._embedder.embed(queries)
            check_vectors(
                vectors, expected_count=len(queries), dimensions=self._embedder.dimensions
            )
        except EmbeddingUnavailableError as exc:
            logger.warning("query embedding failed; searching by keyword only: %s", exc)
            return KnowledgeReasonCode.EMBEDDING_FAILED, None
        return None, vectors

    def _keyword_candidates(
        self, conn: Connection, text: str, request: KnowledgeSearchRequest
    ) -> list[Candidate]:
        terms = keyword_terms(text)
        if not terms:
            return []
        # Score = distinct query lexemes the passage covers, plus ts_rank_cd scaled into [0, 1)
        # (flag 32) to order passages that cover the same number of terms.
        query = sql.SQL(
            "SELECT p.passage_id,"
            " cardinality(ARRAY("
            "   SELECT unnest(tsvector_to_array(p.search_tsv))"
            "   INTERSECT SELECT unnest(tsvector_to_array(to_tsvector('english', %(words)s)))"
            " )) + ts_rank_cd(p.search_tsv, q.query, 32) AS score"
            " FROM {schema}.passages AS p,"
            " websearch_to_tsquery('english', %(terms)s) AS q(query)"
            " WHERE p.search_tsv @@ q.query {filters}"
            " ORDER BY score DESC, p.passage_id LIMIT %(depth)s"
        ).format(schema=sql.Identifier(self._schema), filters=_FILTERS)
        params = {**_filter_params(request), "terms": terms, "words": terms.replace(" or ", " ")}
        rows = conn.execute(query, params).fetchall()
        return [Candidate(passage_id, float(score)) for passage_id, score in rows]

    def _vector_candidates(
        self, conn: Connection, vector: list[float], request: KnowledgeSearchRequest
    ) -> list[Candidate]:
        query = sql.SQL(
            "SELECT p.passage_id, 1 - (p.embedding <=> %(vector)s) AS score"
            " FROM {schema}.passages AS p WHERE p.embedding IS NOT NULL {filters}"
            " ORDER BY p.embedding <=> %(vector)s, p.passage_id LIMIT %(depth)s"
        ).format(schema=sql.Identifier(self._schema), filters=_FILTERS)
        params = {**_filter_params(request), "vector": Vector(vector)}
        rows = conn.execute(query, params).fetchall()
        return [Candidate(passage_id, float(score)) for passage_id, score in rows]

    def _hydrate(self, conn: Connection, fused: list[FusedHit]) -> list[KnowledgePassageHit]:
        rows = {
            row["passage_id"]: row
            for row in self._passage_rows(conn, [h.passage_id for h in fused])
        }
        return [
            KnowledgePassageHit(
                passage=_passage_from_row(rows[hit.passage_id]),
                score=hit.score,
                keyword_rank=hit.keyword_rank,
                vector_rank=hit.vector_rank,
                card_ids=rows[hit.passage_id]["card_ids"],
            )
            for hit in fused
        ]

    def _passage_rows(self, conn: Connection, passage_ids: list[str]) -> list[dict[str, Any]]:
        if not passage_ids:
            return []
        query = sql.SQL(
            "SELECT p.passage_id, p.locator, p.heading, p.body, p.topics, p.care_settings,"
            " s.source_id, s.publisher, s.title, s.url, s.scope, s.retrieved_on,"
            " s.content_sha256 AS source_sha256,"
            " ARRAY(SELECT cp.card_id FROM {schema}.card_passages AS cp"
            "       WHERE cp.passage_id = p.passage_id ORDER BY cp.card_id) AS card_ids"
            " FROM {schema}.passages AS p JOIN {schema}.sources AS s USING (source_id)"
            " WHERE p.passage_id = ANY(%s)"
        ).format(schema=sql.Identifier(self._schema))
        with conn.cursor(row_factory=dict_row) as cursor:
            return cursor.execute(query, [passage_ids]).fetchall()


def keyword_terms(text: str) -> str:
    """OR the words together so a passage need not contain every term; ranking then rewards
    passages that cover more of them."""
    words = dict.fromkeys(word for word in _WORD.findall(text.lower()) if word != "or")
    return " or ".join(words)


def _filter_params(request: KnowledgeSearchRequest) -> dict[str, Any]:
    return {
        "topics": [topic.value for topic in request.topics],
        "general": KnowledgeTopic.GENERAL_INVESTIGATION.value,
        "care_setting": request.care_setting.value if request.care_setting else None,
        "depth": LIST_DEPTH,
    }


def _passage_from_row(row: dict[str, Any]) -> KnowledgePassage:
    return KnowledgePassage(
        passage_id=row["passage_id"],
        citation_id=public_guidance_citation(row["passage_id"]),
        source=KnowledgeSource(
            source_id=row["source_id"],
            publisher=row["publisher"],
            title=row["title"],
            url=row["url"],
            scope=row["scope"],
            retrieved_on=row["retrieved_on"],
            content_sha256=row["source_sha256"],
        ),
        locator=row["locator"],
        heading=row["heading"],
        text=row["body"],
        topics=row["topics"],
        care_settings=row["care_settings"],
    )


def _passage_read(status: SourceStatus, reason: str) -> KnowledgePassageRead:
    return KnowledgePassageRead(
        status=status, source_id=PUBLIC_GUIDANCE_SOURCE_ID, reason_code=reason
    )


def _check_schema_name(schema: str) -> None:
    if not _SCHEMA_NAME.fullmatch(schema):
        raise ValueError(f"invalid knowledge schema name {schema!r}")


def _ddl(schema: str) -> sql.Composed:
    text = resources.files("investigator.knowledge").joinpath("schema.sql").read_text("utf-8")
    return sql.SQL(text).format(schema=sql.Identifier(schema))


def _check_existing_version(conn: Connection, schema: str) -> None:
    exists = conn.execute(
        "SELECT to_regclass(%s) IS NOT NULL",
        [sql.Identifier(schema, "corpus_meta").as_string(conn)],
    ).fetchone()
    if not exists or not exists[0]:
        return
    query = sql.SQL("SELECT schema_version FROM {}.corpus_meta").format(sql.Identifier(schema))
    row = conn.execute(query).fetchone()
    if row is not None and row[0] != SCHEMA_VERSION:
        raise KnowledgeSchemaError(
            f"schema {schema!r} holds knowledge schema v{row[0]}; this app needs"
            f" v{SCHEMA_VERSION}. Drop the schema and run init-knowledge again."
        )


def _replace_corpus(conn: Connection, schema: str, bundle: KnowledgeBundle) -> None:
    def q(statement: str) -> sql.Composed:
        return sql.SQL(statement).format(s=sql.Identifier(schema))

    conn.execute(q("TRUNCATE {s}.card_passages, {s}.cards, {s}.passages, {s}.sources"))
    with conn.cursor() as cursor:
        cursor.executemany(
            q(
                "INSERT INTO {s}.sources (source_id, publisher, title, url, scope, retrieved_on,"
                " content_sha256) VALUES (%s, %s, %s, %s, %s, %s, %s)"
            ),
            [
                (
                    s.source_id,
                    s.publisher,
                    s.title,
                    str(s.url),
                    s.scope,
                    s.retrieved_on,
                    s.content_sha256,
                )
                for s in bundle.manifest.sources
            ],
        )
        cursor.executemany(
            q(
                "INSERT INTO {s}.passages (passage_id, source_id, locator, heading, body, topics,"
                " care_settings, content_sha256, embedding)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)"
            ),
            [
                (
                    p.passage_id,
                    p.source_id,
                    p.locator,
                    p.heading,
                    p.text,
                    [topic.value for topic in p.topics],
                    [setting.value for setting in p.care_settings],
                    p.content_sha256,
                    Vector(bundle.vectors[p.passage_id]) if bundle.vectors else None,
                )
                for p in bundle.passages
            ],
        )
        cursor.executemany(
            q("INSERT INTO {s}.cards (card_id, kind, body) VALUES (%s, %s, %s::jsonb)"),
            [(c.card_id, c.kind.value, c.model_dump_json()) for c in bundle.cards],
        )
        cursor.executemany(
            q("INSERT INTO {s}.card_passages (card_id, passage_id) VALUES (%s, %s)"),
            [(c.card_id, pid) for c in bundle.cards for pid in sorted(c.passage_ids())],
        )
    fp = bundle.fingerprint
    conn.execute(
        q(
            "INSERT INTO {s}.corpus_meta (singleton, schema_version, bundle_version,"
            " corpus_sha256, embedding_model, embedding_dimensions, loaded_at)"
            " VALUES (true, %s, %s, %s, %s, %s, now())"
            " ON CONFLICT (singleton) DO UPDATE SET schema_version = EXCLUDED.schema_version,"
            " bundle_version = EXCLUDED.bundle_version, corpus_sha256 = EXCLUDED.corpus_sha256,"
            " embedding_model = EXCLUDED.embedding_model,"
            " embedding_dimensions = EXCLUDED.embedding_dimensions, loaded_at = now()"
        ),
        [
            SCHEMA_VERSION,
            fp.bundle_version,
            fp.corpus_sha256,
            fp.embedding_model,
            fp.embedding_dimensions,
        ],
    )


def open_postgres_reader(
    database_url: str,
    bundle: KnowledgeBundle,
    *,
    embedder: TextEmbedder | None,
    schema: str = DEFAULT_SCHEMA,
) -> PostgresKnowledgeReader:
    return PostgresKnowledgeReader(
        connection_factory(database_url),
        corpus=bundle.fingerprint,
        thresholds=bundle.manifest.retrieval,
        embedder=embedder,
        schema=schema,
    )
