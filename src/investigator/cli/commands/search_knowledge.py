"""``search-knowledge``: run one hybrid search from the command line and print the result."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from investigator.config import Settings
from investigator.contracts.common import CareSetting, SourceStatus
from investigator.contracts.knowledge import KnowledgeSearchRequest, KnowledgeTopic
from investigator.knowledge.bundle import BundleError, load_bundle
from investigator.knowledge.embeddings import query_embedder_for
from investigator.knowledge.postgres import DEFAULT_SCHEMA, open_postgres_reader
from investigator.knowledge.settings import DEFAULT_BUNDLE_DIR, KnowledgeSettings


def register(subparsers: Any) -> None:
    parser: argparse.ArgumentParser = subparsers.add_parser(
        "search-knowledge",
        help="Search the loaded public guidance with generic terms and print the result as JSON.",
    )
    parser.add_argument("queries", nargs="+", help="One to four generic search phrases.")
    parser.add_argument(
        "--topic", action="append", default=[], choices=[t.value for t in KnowledgeTopic]
    )
    parser.add_argument("--care-setting", choices=[c.value for c in CareSetting], default=None)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE_DIR)
    parser.add_argument("--schema", default=DEFAULT_SCHEMA)
    parser.set_defaults(handler=run)


def run(args: argparse.Namespace) -> int:
    database_url = KnowledgeSettings.from_env().database_url
    if database_url is None:
        print("Set DATABASE_URL to a PostgreSQL database with pgvector.", file=sys.stderr)
        return 1
    try:
        request = KnowledgeSearchRequest(
            queries=args.queries,
            topics=args.topic,
            care_setting=args.care_setting,
            limit=args.limit,
        )
        bundle = load_bundle(args.bundle)
    except (ValidationError, BundleError) as exc:
        print(f"Cannot search: {exc}", file=sys.stderr)
        return 2
    embedder = query_embedder_for(bundle.fingerprint, Settings.from_env().openai_api_key())
    reader = open_postgres_reader(database_url, bundle, embedder=embedder, schema=args.schema)
    result = reader.search(request)
    print(result.model_dump_json(indent=2))
    return 1 if result.status is SourceStatus.ERROR else 0
