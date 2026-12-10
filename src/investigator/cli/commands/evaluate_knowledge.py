"""``evaluate-knowledge``: measure keyword, semantic and hybrid retrieval on the query set and
optionally calibrate the cosine cutoff on the tuning split."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import psycopg
from pydantic import ValidationError

from investigator.config import Settings
from investigator.knowledge.build import record_calibrated_thresholds
from investigator.knowledge.bundle import BundleError, load_bundle
from investigator.knowledge.embeddings import query_embedder_for
from investigator.knowledge.evaluation import (
    Calibration,
    RankedCase,
    SearchMode,
    Split,
    calibrate,
    load_eval_set,
    score,
)
from investigator.knowledge.postgres import (
    DEFAULT_SCHEMA,
    KnowledgeUnavailableError,
    open_postgres_reader,
)
from investigator.knowledge.settings import DEFAULT_BUNDLE_DIR, KnowledgeSettings

DEFAULT_QUERIES = DEFAULT_BUNDLE_DIR / "evaluation" / "queries.json"


def register(subparsers: Any) -> None:
    parser: argparse.ArgumentParser = subparsers.add_parser(
        "evaluate-knowledge",
        help="Score keyword, semantic and hybrid retrieval on the evaluation queries.",
    )
    parser.add_argument("--queries", type=Path, default=DEFAULT_QUERIES)
    parser.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE_DIR)
    parser.add_argument("--schema", default=DEFAULT_SCHEMA)
    parser.add_argument(
        "--calibrate", action="store_true", help="Choose the cosine cutoff on the tuning split."
    )
    parser.add_argument(
        "--write", action="store_true", help="With --calibrate, store the cutoff in the manifest."
    )
    parser.add_argument("--report", type=Path, default=None, help="Also write the report here.")
    parser.set_defaults(handler=run)


def run(args: argparse.Namespace) -> int:
    database_url = KnowledgeSettings.from_env().database_url
    if database_url is None:
        print("Set DATABASE_URL to a PostgreSQL database with pgvector.", file=sys.stderr)
        return 1
    try:
        bundle = load_bundle(args.bundle)
        eval_set = load_eval_set(args.queries)
    except (BundleError, ValidationError, OSError) as exc:
        print(f"Cannot evaluate: {exc}", file=sys.stderr)
        return 2
    known = {passage.passage_id for passage in bundle.passages}
    unknown = sorted({pid for case in eval_set.cases for pid in case.expected} - known)
    if unknown:
        print(f"Expected passages missing from the bundle: {unknown}", file=sys.stderr)
        return 2

    embedder = query_embedder_for(
        bundle.fingerprint, Settings.from_env().openai_api_key(), max_retries=5
    )
    reader = open_postgres_reader(database_url, bundle, embedder=embedder, schema=args.schema)
    ranked: list[RankedCase] = []
    skipped: set[str] = set()
    try:
        for case in eval_set.cases:
            reason, candidates = reader.rank_candidates(case.request())
            if reason is not None:
                skipped.add(reason.value)
            ranked.append(RankedCase(case=case, candidates=candidates))
    except (KnowledgeUnavailableError, psycopg.Error) as exc:
        print(f"Evaluation failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    thresholds = bundle.manifest.retrieval
    semantic = not skipped
    calibration = calibrate(ranked) if args.calibrate and semantic else None
    keyword_min = calibration.min_keyword_rank if calibration else thresholds.min_keyword_rank
    cosine_min = calibration.min_cosine if calibration else thresholds.min_cosine_similarity
    lines = _report(
        bundle.fingerprint.describe(),
        ranked,
        keyword_min,
        cosine_min,
        skipped,
        calibration,
        calibrated=thresholds.calibrated,
    )
    if args.calibrate and not semantic:
        lines.append("\nCalibration skipped: semantic search did not run.")
    text = "\n".join(lines) + "\n"
    print(text)
    if args.report is not None:
        args.report.write_text(text, encoding="utf-8", newline="\n")
    if args.write and calibration is not None:
        updated = record_calibrated_thresholds(
            args.bundle, min_keyword_rank=keyword_min, min_cosine_similarity=cosine_min
        )
        print(
            f"Stored keyword minimum {keyword_min} and cosine cutoff {cosine_min}:"
            f" {updated.fingerprint.describe()}. Rerun init-knowledge."
        )
    return 0


def _report(
    corpus: str,
    ranked: list[RankedCase],
    keyword_min: float,
    cosine_min: float,
    skipped: set[str],
    calibration: Calibration | None,
    *,
    calibrated: bool,
) -> list[str]:
    modes = [SearchMode.KEYWORD] + ([SearchMode.SEMANTIC, SearchMode.HYBRID] if not skipped else [])
    origin = (
        " (chosen on the tuning split in this run)"
        if calibration
        else " (calibrated on the tuning split)"
        if calibrated
        else " (not calibrated)"
    )
    lines = [
        "# Knowledge retrieval evaluation",
        "",
        f"- Corpus: {corpus}",
        f"- Cases: {len(ranked)} (a related case passes when an expected passage is in the top 5;"
        " an unrelated case passes when nothing qualifies)",
        "- Semantic search: "
        + ("ran" if not skipped else f"not run ({', '.join(sorted(skipped))})"),
        f"- Thresholds: keyword minimum {keyword_min}, cosine cutoff {cosine_min}{origin}",
        "",
        "| Split | Mode | Passed | Misses |",
        "|---|---|---|---|",
    ]
    for split in Split:
        for mode in modes:
            result = score(
                ranked, mode, min_keyword_rank=keyword_min, min_cosine=cosine_min, split=split
            )
            misses = ", ".join(result.misses) or "none"
            lines.append(
                f"| {split.value} | {mode.value} | {result.passed}/{result.total} | {misses} |"
            )
    if calibration:
        lines += [
            "",
            "Calibration, hybrid passes on the tuning split (keyword minimum x cosine cutoff):",
            "",
            "| Keyword minimum | Cosine cutoff | Passed |",
            "|---|---|---|",
        ]
        lines += [
            f"| {keyword} | {cosine} | {result.passed}/{result.total} |"
            for keyword, cosine, result in calibration.table
        ]
    return lines
