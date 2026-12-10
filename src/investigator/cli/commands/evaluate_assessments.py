"""``evaluate-assessments``: grade drafts against the golden cases. By default it grades the
loaded batch with no model call; ``--compare-guidance`` reruns them with and without retrieval."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from investigator.assessments.golden import (
    DEFAULT_GOLDEN_PATH,
    GoldenCase,
    GoldenResult,
    grade,
    load_golden,
)
from investigator.assessments.store import AssessmentStore
from investigator.assessments.triage import Triage
from investigator.cli.commands._assessment_setup import (
    BLOCKED_WITHOUT_MODEL,
    knowledge,
    live_model,
    read_referrals,
)
from investigator.config import Settings
from investigator.contracts.assessment_detail import AssessmentRecord
from investigator.knowledge.settings import DEFAULT_BUNDLE_DIR
from investigator.referrals import ReferralSettings
from investigator.rules import evaluate_batch
from investigator.storage.sqlite import migrate


def register(subparsers: Any) -> None:
    parser: argparse.ArgumentParser = subparsers.add_parser(
        "evaluate-assessments",
        help="Grade AI drafts against the golden cases; optionally compare with and without RAG.",
    )
    parser.add_argument("--golden", type=Path, default=DEFAULT_GOLDEN_PATH)
    parser.add_argument("--input", type=Path, default=None, help="Referral CSV.")
    parser.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE_DIR)
    parser.add_argument(
        "--compare-guidance",
        action="store_true",
        help="Run the golden cases twice, with and without public guidance (needs a model key).",
    )
    parser.set_defaults(handler=run)


def run(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    golden = load_golden(args.golden)
    if not args.compare_guidance:
        return _grade_loaded_batch(settings, golden)
    model = live_model(settings)
    if model is None:
        print(BLOCKED_WITHOUT_MODEL, file=sys.stderr)
        return 1
    referrals = read_referrals(args.input or ReferralSettings.from_env().csv_path)
    if referrals is None:
        return 1
    report = evaluate_batch(referrals)
    case_ids = [case.case_id for case in golden]
    # Same model, prompt, evidence and settings; only the retrieved guidance differs.
    for label, enabled in (("with guidance", True), ("without guidance", False)):
        guidance = knowledge(args.bundle, settings, enabled=enabled)
        triage = Triage(model=model, knowledge=guidance.reader, corpus=guidance.corpus)
        batch = triage.run(report, case_ids=case_ids)
        print(f"\n{label}: {guidance.note}")
        _print_results(_grade_all(golden, list(batch.records)))
    print("\nCode checks only. Read the drafts to judge reasoning quality (design plan section 5).")
    return 0


def _grade_loaded_batch(settings: Settings, golden: list[GoldenCase]) -> int:
    migrate(settings.sqlite_path)
    store = AssessmentStore(settings.sqlite_path)
    stored = store.current_batch()
    if stored is None:
        print("No assessment batch is loaded. Run load-replay or assess first.", file=sys.stderr)
        return 1
    print(f"Batch {stored.info.batch_id} ({stored.info.provenance.value}, {stored.info.model})")
    _print_results(_grade_all(golden, store.current_records(stored.info.batch_id)))
    return 0


def _grade_all(golden: list[GoldenCase], records: list[AssessmentRecord]) -> list[GoldenResult]:
    by_case = {record.summary.ref.case_id: record for record in records}
    results = []
    for case in golden:
        record = by_case.get(case.case_id)
        if record is None:
            results.append(GoldenResult(case.case_id, False, ("not in this batch",), 0))
        else:
            results.append(grade(record, case))
    return results


def _print_results(results: list[GoldenResult]) -> None:
    passed = sum(result.passed for result in results)
    print(f"Golden cases passed: {passed}/{len(results)}")
    for result in results:
        status = "pass" if result.passed else "MISS"
        print(f"  {result.case_id:<8} {status:<5} guidance links: {result.guidance_links}")
        for miss in result.misses:
            print(f"           - {miss}")
