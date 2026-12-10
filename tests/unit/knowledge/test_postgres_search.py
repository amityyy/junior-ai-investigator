"""Integration tests against PostgreSQL with pgvector. Each test uses its own schema."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest
from psycopg import sql

from investigator.cli import main
from investigator.config import env_value
from investigator.contracts.common import CareSetting, SourceStatus
from investigator.contracts.knowledge import (
    KnowledgeReasonCode,
    KnowledgeSearchRead,
    KnowledgeSearchRequest,
    KnowledgeTopic,
    RetrievalMode,
)
from investigator.knowledge.bundle import KnowledgeBundle, load_bundle
from investigator.knowledge.embeddings import TextEmbedder, query_embedder_for
from investigator.knowledge.evaluation import (
    CaseKind,
    EvalCase,
    RankedCase,
    SearchMode,
    Split,
    score,
)
from investigator.knowledge.postgres import (
    SCHEMA_VERSION,
    ConnectionFactory,
    KnowledgeSchemaError,
    PostgresKnowledgeReader,
    initialize_knowledge,
)
from tests.unit.knowledge.fakes import (
    FIXTURE_BUNDLE,
    REAL_BUNDLE,
    FailingEmbedder,
    FakeEmbedder,
)

pytestmark = pytest.mark.postgres
Reason = KnowledgeReasonCode


def _reader(
    connect: ConnectionFactory,
    bundle: KnowledgeBundle,
    schema: str,
    embedder: TextEmbedder | None = None,
) -> PostgresKnowledgeReader:
    return PostgresKnowledgeReader(
        connect,
        corpus=bundle.fingerprint,
        thresholds=bundle.manifest.retrieval,
        embedder=embedder,
        schema=schema,
    )


@pytest.fixture
def loaded(
    connect: ConnectionFactory, fixture_bundle: KnowledgeBundle, knowledge_schema: str
) -> str:
    initialize_knowledge(connect, fixture_bundle, schema=knowledge_schema)
    return knowledge_schema


def _search(reader: PostgresKnowledgeReader, *queries: str, **options: Any) -> KnowledgeSearchRead:
    return reader.search(KnowledgeSearchRequest(queries=list(queries), **options))


def _ids(read: KnowledgeSearchRead) -> list[str]:
    assert read.data is not None, read
    return [hit.passage.passage_id for hit in read.data.passages]


def test_init_without_a_model_key_loads_the_bundle_and_can_rerun(
    connect: ConnectionFactory,
    knowledge_schema: str,
    postgres_url: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DATABASE_URL", postgres_url)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    args = ["init-knowledge", "--bundle", str(FIXTURE_BUNDLE), "--schema", knowledge_schema]

    assert main(args) == 0
    assert main(args) == 0

    assert "6 passages, 2 cards, 6 embedded passages" in capsys.readouterr().out
    with connect() as conn:
        counts = conn.execute(
            sql.SQL(
                "SELECT (SELECT count(*) FROM {s}.passages),"
                " (SELECT count(*) FROM {s}.corpus_meta),"
                " (SELECT schema_version FROM {s}.corpus_meta)"
            ).format(s=sql.Identifier(knowledge_schema))
        ).fetchone()
    assert counts == (6, 1, SCHEMA_VERSION)


def test_exact_terms_rank_the_matching_passage_first_in_both_lists(
    connect: ConnectionFactory, fixture_bundle: KnowledgeBundle, loaded: str
) -> None:
    read = _search(_reader(connect, fixture_bundle, loaded, FakeEmbedder()), "duplicate payment")

    assert read.data is not None
    assert read.data.mode is RetrievalMode.HYBRID
    top = read.data.passages[0]
    assert (top.passage.passage_id, top.keyword_rank, top.vector_rank) == (
        "fx-duplicate-payment",
        1,
        1,
    )
    assert top.passage.citation_id == "K:fx-duplicate-payment"
    assert top.passage.source.scope.startswith("Synthetic test fixture")
    assert top.passage.locator == "Fixture section"
    assert top.card_ids == ["card-signal-fx-duplicate"]


def test_a_paraphrase_with_no_shared_words_is_found_by_vector_search(
    connect: ConnectionFactory, fixture_bundle: KnowledgeBundle, loaded: str
) -> None:
    read = _search(_reader(connect, fixture_bundle, loaded, FakeEmbedder()), "money sent twice")

    assert _ids(read) == ["fx-duplicate-payment"]
    assert read.data is not None
    assert read.data.passages[0].keyword_rank is None


def test_unrelated_terms_return_empty_rather_than_weak_matches(
    connect: ConnectionFactory, fixture_bundle: KnowledgeBundle, loaded: str
) -> None:
    read = _search(
        _reader(connect, fixture_bundle, loaded, FakeEmbedder()), "quantum chromodynamics"
    )

    assert (read.status, read.reason_code) == (SourceStatus.EMPTY, Reason.NO_RELEVANT_GUIDANCE)


def test_a_concern_and_its_legitimate_alternative_are_searched_together(
    connect: ConnectionFactory, fixture_bundle: KnowledgeBundle, loaded: str
) -> None:
    reader = _reader(connect, fixture_bundle, loaded, FakeEmbedder())

    read = _search(reader, "duplicate payment", "corrected claim reversal", limit=2)

    assert sorted(_ids(read)) == ["fx-corrected-claim", "fx-duplicate-payment"]


def test_an_embedding_failure_falls_back_to_keyword_results(
    connect: ConnectionFactory, fixture_bundle: KnowledgeBundle, loaded: str
) -> None:
    read = _search(_reader(connect, fixture_bundle, loaded, FailingEmbedder()), "duplicate payment")

    assert read.data is not None
    assert (read.data.mode, read.data.degraded_reason) == (
        RetrievalMode.KEYWORD_ONLY,
        Reason.EMBEDDING_FAILED,
    )
    assert _ids(read)[0] == "fx-duplicate-payment"


def test_an_embedding_failure_with_no_keyword_match_is_an_error_not_empty(
    connect: ConnectionFactory, fixture_bundle: KnowledgeBundle, loaded: str
) -> None:
    read = _search(_reader(connect, fixture_bundle, loaded, FailingEmbedder()), "money sent twice")

    assert (read.status, read.reason_code) == (SourceStatus.ERROR, Reason.EMBEDDING_FAILED)


def test_without_a_key_search_is_keyword_only_and_says_so(
    connect: ConnectionFactory, fixture_bundle: KnowledgeBundle, loaded: str
) -> None:
    reader = _reader(connect, fixture_bundle, loaded, embedder=None)

    hit = _search(reader, "duplicate payment")
    miss = _search(reader, "money sent twice")

    assert hit.data is not None
    assert hit.data.degraded_reason == Reason.EMBEDDING_NOT_CONFIGURED
    assert (miss.status, miss.reason_code) == (SourceStatus.EMPTY, Reason.NO_KEYWORD_MATCH)


def test_a_storage_failure_is_an_error(
    connect: ConnectionFactory, fixture_bundle: KnowledgeBundle, loaded: str
) -> None:
    with connect() as conn:
        conn.execute(sql.SQL("DROP TABLE {}.passages CASCADE").format(sql.Identifier(loaded)))

    read = _search(_reader(connect, fixture_bundle, loaded, FakeEmbedder()), "duplicate payment")

    assert (read.status, read.reason_code) == (SourceStatus.ERROR, Reason.READ_FAILED)


def test_search_refuses_a_corpus_other_than_the_one_expected(
    connect: ConnectionFactory, fixture_bundle: KnowledgeBundle, loaded: str
) -> None:
    other = dataclasses.replace(fixture_bundle, fingerprint=load_bundle(REAL_BUNDLE).fingerprint)

    read = _search(_reader(connect, other, loaded), "duplicate payment")

    assert (read.status, read.reason_code) == (SourceStatus.ERROR, Reason.CORPUS_MISMATCH)


def test_an_uninitialized_schema_is_reported(
    connect: ConnectionFactory, fixture_bundle: KnowledgeBundle, knowledge_schema: str
) -> None:
    read = _search(_reader(connect, fixture_bundle, knowledge_schema), "duplicate payment")

    assert (read.status, read.reason_code) == (
        SourceStatus.ERROR,
        Reason.KNOWLEDGE_NOT_INITIALIZED,
    )


def test_filters_keep_general_guidance_and_drop_other_topics_and_settings(
    connect: ConnectionFactory, fixture_bundle: KnowledgeBundle, loaded: str
) -> None:
    reader = _reader(connect, fixture_bundle, loaded, FakeEmbedder())

    by_topic = _search(reader, "caregiver hours service", topics=[KnowledgeTopic.DUPLICATE_BILLING])
    by_setting = _search(reader, "travel distance caregiver", care_setting=CareSetting.RESIDENTIAL)

    assert "fx-general-records" in _ids(by_topic)
    assert "fx-visit-volume" not in _ids(by_topic)
    assert _ids(by_setting) == ["fx-general-records"]


def test_passages_and_cards_can_be_read_back_for_citations(
    connect: ConnectionFactory, fixture_bundle: KnowledgeBundle, loaded: str
) -> None:
    reader = _reader(connect, fixture_bundle, loaded)

    passage = reader.get_passage("fx-corrected-claim")
    missing = reader.get_passage("fx-not-there")
    cards = reader.list_cards()

    assert passage.data is not None
    assert passage.data.text.startswith("A corrected claim")
    assert (missing.status, missing.reason_code) == (SourceStatus.EMPTY, "no_records")
    assert cards.data is not None
    assert [card.card_id for card in cards.data] == sorted(c.card_id for c in fixture_bundle.cards)
    assert cards.data[1] == next(
        c for c in fixture_bundle.cards if c.card_id == cards.data[1].card_id
    )


def test_an_incompatible_schema_version_is_not_overwritten(
    connect: ConnectionFactory, fixture_bundle: KnowledgeBundle, loaded: str
) -> None:
    with connect() as conn:
        conn.execute(
            sql.SQL("UPDATE {}.corpus_meta SET schema_version = 99").format(sql.Identifier(loaded))
        )

    with pytest.raises(KnowledgeSchemaError, match="v99"):
        initialize_knowledge(connect, fixture_bundle, schema=loaded)


def test_the_real_bundle_loads_and_searches_by_keyword_without_a_key(
    connect: ConnectionFactory, knowledge_schema: str
) -> None:
    bundle = load_bundle(REAL_BUNDLE)
    initialize_knowledge(connect, bundle, schema=knowledge_schema)
    reader = _reader(connect, bundle, knowledge_schema)

    read = _search(
        reader, "duplicate payments same service date", topics=[KnowledgeTopic.DUPLICATE_BILLING]
    )

    assert read.data is not None
    assert read.data.degraded_reason == Reason.EMBEDDING_NOT_CONFIGURED
    top = read.data.passages[0].passage
    assert top.passage_id == "cms-rac-0091-description"
    assert "Medicare" in top.source.scope


def test_ranked_candidates_let_the_evaluation_score_every_mode(
    connect: ConnectionFactory, fixture_bundle: KnowledgeBundle, loaded: str
) -> None:
    case = EvalCase(
        case_id="t-paraphrase",
        split=Split.TUNING,
        kind=CaseKind.PARAPHRASE,
        queries=["money sent twice"],
        expected=["fx-duplicate-payment"],
    )
    reader = _reader(connect, fixture_bundle, loaded, FakeEmbedder())

    skipped, candidates = reader.rank_candidates(case.request())
    ranked = [RankedCase(case=case, candidates=candidates)]

    assert skipped is None
    assert score(ranked, SearchMode.KEYWORD, min_keyword_rank=0.0, min_cosine=0.5).passed == 0
    assert score(ranked, SearchMode.HYBRID, min_keyword_rank=0.0, min_cosine=0.5).passed == 1


def test_evaluate_knowledge_reports_keyword_only_without_a_key(
    loaded: str,
    postgres_url: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    cases = [
        {
            "case_id": "t-exact",
            "split": "tuning",
            "kind": "exact",
            "queries": ["duplicate payment"],
            "expected": ["fx-duplicate-payment"],
        },
        {
            "case_id": "t-paraphrase",
            "split": "tuning",
            "kind": "paraphrase",
            "queries": ["money sent twice"],
            "expected": ["fx-duplicate-payment"],
        },
        {
            "case_id": "h-unrelated",
            "split": "held_out",
            "kind": "unrelated",
            "queries": ["quantum chromodynamics"],
        },
    ]
    queries = tmp_path / "queries.json"
    queries.write_text(json.dumps({"description": "fixture", "cases": cases}), encoding="utf-8")
    monkeypatch.setenv("DATABASE_URL", postgres_url)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    args = ["evaluate-knowledge", "--queries", str(queries), "--bundle", str(FIXTURE_BUNDLE)]

    assert main([*args, "--schema", loaded, "--calibrate"]) == 0

    out = capsys.readouterr().out
    assert "Semantic search: not run (embedding_not_configured)" in out
    assert "| tuning | keyword_only | 1/2 | t-paraphrase |" in out
    assert "| held_out | keyword_only | 1/1 | none |" in out
    assert "Calibration skipped" in out


@pytest.mark.live_model
@pytest.mark.usefixtures("live_model")
def test_live_hybrid_search_finds_a_paraphrase_in_the_real_corpus(
    connect: ConnectionFactory, knowledge_schema: str
) -> None:
    bundle = load_bundle(REAL_BUNDLE)
    initialize_knowledge(connect, bundle, schema=knowledge_schema)
    embedder = query_embedder_for(bundle.fingerprint, env_value("OPENAI_API_KEY"))
    reader = _reader(connect, bundle, knowledge_schema, embedder)

    read = _search(reader, "same visit paid twice on two separate bills")

    assert read.data is not None
    assert read.data.mode is RetrievalMode.HYBRID
    assert "cms-rac-0091-description" in _ids(read)
