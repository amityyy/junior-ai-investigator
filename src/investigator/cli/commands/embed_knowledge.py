"""``embed-knowledge``: build a bundle's passage embeddings with the OpenAI API."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from investigator.config import Settings
from investigator.knowledge.build import embed_bundle
from investigator.knowledge.bundle import BundleError
from investigator.knowledge.embeddings import (
    DEFAULT_EMBEDDING_DIMENSIONS,
    DEFAULT_EMBEDDING_MODEL,
    EmbeddingUnavailableError,
    OpenAIEmbedder,
)
from investigator.knowledge.settings import DEFAULT_BUNDLE_DIR


def register(subparsers: Any) -> None:
    parser: argparse.ArgumentParser = subparsers.add_parser(
        "embed-knowledge",
        help="Embed every passage in a knowledge bundle (needs OPENAI_API_KEY).",
    )
    parser.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE_DIR)
    parser.add_argument("--model", default=DEFAULT_EMBEDDING_MODEL)
    parser.add_argument("--dimensions", type=int, default=DEFAULT_EMBEDDING_DIMENSIONS)
    parser.set_defaults(handler=run)


def run(args: argparse.Namespace) -> int:
    api_key = Settings.from_env().openai_api_key()
    if api_key is None:
        print("Set OPENAI_API_KEY to build embeddings.", file=sys.stderr)
        return 1
    embedder = OpenAIEmbedder(
        api_key=api_key, model=args.model, dimensions=args.dimensions, max_retries=5
    )
    try:
        bundle = embed_bundle(args.bundle, embedder)
    except (BundleError, EmbeddingUnavailableError, OSError, ValueError) as exc:
        print(f"Embedding failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(f"Embedded {len(bundle.vectors)} passages: {bundle.fingerprint.describe()}.")
    print("Calibrate retrieval.min_cosine_similarity before relying on semantic results.")
    return 0
