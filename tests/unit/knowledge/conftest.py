"""Knowledge test fixtures. PostgreSQL tests each get their own schema, dropped afterwards."""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import psycopg
import pytest
from psycopg import sql

from investigator.knowledge.bundle import KnowledgeBundle, load_bundle
from investigator.knowledge.postgres import ConnectionFactory, connection_factory
from tests.unit.knowledge.fakes import FIXTURE_BUNDLE


@pytest.fixture
def fixture_bundle() -> KnowledgeBundle:
    return load_bundle(FIXTURE_BUNDLE)


@pytest.fixture
def connect(postgres_url: str) -> ConnectionFactory:
    return connection_factory(postgres_url)


@pytest.fixture
def knowledge_schema(postgres_url: str) -> Iterator[str]:
    schema = f"knowledge_test_{uuid.uuid4().hex[:12]}"
    yield schema
    with psycopg.connect(postgres_url, autocommit=True) as conn:
        conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))
