"""``init-knowledge``: load the public-guidance bundle into PostgreSQL. Never calls a model."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import psycopg

from investigator.knowledge.bundle import BundleError, load_bundle
from investigator.knowledge.postgres import (
    DEFAULT_SCHEMA,
    KnowledgeSchemaError,
    connection_factory,
    initialize_knowledge,
)
from investigator.knowledge.settings import DEFAULT_BUNDLE_DIR, KnowledgeSettings


def register(subparsers: Any) -> None:
    parser: argparse.ArgumentParser = subparsers.add_parser(
        "init-knowledge",
        help="Load the public-guidance bundle into PostgreSQL (needs DATABASE_URL, no model key).",
    )
    parser.add_argument(
        "--bundle",
        type=Path,
        default=DEFAULT_BUNDLE_DIR,
        help=f"Bundle directory. Defaults to {DEFAULT_BUNDLE_DIR.as_posix()}.",
    )
    parser.add_argument(
        "--schema", default=DEFAULT_SCHEMA, help=f"PostgreSQL schema. Defaults to {DEFAULT_SCHEMA}."
    )
    parser.set_defaults(handler=run)


def run(args: argparse.Namespace) -> int:
    database_url = KnowledgeSettings.from_env().database_url
    if database_url is None:
        print("Set DATABASE_URL to a PostgreSQL database with pgvector.", file=sys.stderr)
        return 1
    try:
        bundle = load_bundle(args.bundle)
    except BundleError as exc:
        print(f"Invalid knowledge bundle {args.bundle}:", file=sys.stderr)
        for issue in exc.issues:
            print(f"  - {issue}", file=sys.stderr)
        return 1
    try:
        summary = initialize_knowledge(connection_factory(database_url), bundle, schema=args.schema)
    except (psycopg.Error, KnowledgeSchemaError, ValueError) as exc:
        print(f"Knowledge init failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(f"Loaded {summary.fingerprint.describe()} into schema {args.schema!r}.")
    print(
        f"{summary.sources} sources, {summary.passages} passages, {summary.cards} cards,"
        f" {summary.embedded_passages} embedded passages."
    )
    if not bundle.has_embeddings:
        print(
            "This bundle has no embeddings, so search runs keyword only. Build them with"
            " `python -m investigator embed-knowledge` (needs OPENAI_API_KEY)."
        )
    return 0
