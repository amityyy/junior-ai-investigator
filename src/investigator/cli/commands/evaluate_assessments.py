"""``evaluate-assessments``: grade drafts against the golden cases. By default it grades the
loaded batch with no model call and summarizes how the AI used each signal. ``--compare-guidance``
reruns the golden cases with and without retrieval, ``--runs N`` reruns them N times to show how
stable the calls are, and ``--counterfactuals`` changes inputs of real cases to check the call
moves the right way. Live modes reuse the loaded batch's signal guide, so only cases vary."""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from investigator.assessments.counterfactual import (
    DEFAULT_COUNTERFACTUALS_PATH,
    load_counterfactuals,
    run_counterfactuals,
    strongest_thread,
)
from investigator.assessments.golden import (
    DEFAULT_GOLDEN_PATH,
    GoldenCase,
    GoldenResult,
    consistency,
    grade,
    load_golden,
)
from investigator.assessments.guide_writer import write_signal_guide
from investigator.assessments.model import AssessmentModel
from investigator.assessments.signal_context import SIGNALS, BatchSignals
from investigator.assessments.store import AssessmentStore
from investigator.assessments.triage import Triage
from investigator.cli.commands._assessment_setup import (
    BLOCKED_WITHOUT_MODEL,
    knowledge,
    live_model,
    read_referrals,
)
from investigator.config import Settings
from investigator.contracts.assessment_detail import AssessmentRecord, SignalWeight
from investigator.contracts.signal_guide import SignalGuide
from investigator.knowledge.settings import DEFAULT_BUNDLE_DIR
from investigator.referrals import ReferralSettings
from investigator.rules import BaselineReport, evaluate_batch
from investigator.storage.sqlite import migrate


def register(subparsers: Any) -> None:
    parser: argparse.ArgumentParser = subparsers.add_parser(
        "evaluate-assessments",
        help="Grade AI drafts against the golden cases; optionally compare with and without RAG.",
    )
    parser.add_argument("--golden", type=Path, default=DEFAULT_GOLDEN_PATH)
    parser.add_argument("--input", type=Path, default=None, help="Referral CSV.")
    parser.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE_DIR)
    live = parser.add_mutually_exclusive_group()
    live.add_argument(
        "--compare-guidance",
        action="store_true",
        help="Run the golden cases twice, with and without public guidance (needs a model key).",
    )
    live.add_argument(
        "--runs",
        type=int,
        default=0,
        metavar="N",
        help="Run the golden cases N times with guidance and report whether the risk level and "
        "call stay the same (needs a model key). Nothing is saved.",
    )
    live.add_argument(
        "--counterfactuals",
        nargs="?",
        type=Path,
        const=DEFAULT_COUNTERFACTUALS_PATH,
        default=None,
        metavar="FILE",
        help="Change inputs of real cases and check the call moves as expected (needs a model "
        f"key; default {DEFAULT_COUNTERFACTUALS_PATH}). Nothing is saved.",
    )
    parser.set_defaults(handler=run)


def run(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    golden = load_golden(args.golden)
    if not args.compare_guidance and not args.runs and not args.counterfactuals:
        return _grade_loaded_batch(settings, golden)
    if args.runs < 0 or args.runs == 1:
        print("--runs needs at least 2 runs to compare.", file=sys.stderr)
        return 1
    model = live_model(settings)
    if model is None:
        print(BLOCKED_WITHOUT_MODEL, file=sys.stderr)
        return 1
    csv_path = args.input or ReferralSettings.from_env().csv_path
    referrals = read_referrals(csv_path)
    if referrals is None:
        return 1
    report = evaluate_batch(referrals)
    guide = _signal_guide(settings, model, report)
    print(f"Signal guide {guide.guide_id}")
    if args.counterfactuals:
        return _counterfactuals(args, settings, model, csv_path, guide)
    if args.runs:
        return _consistency(args, settings, model, report, golden, guide)
    case_ids = [case.case_id for case in golden]
    # Same model, prompt, evidence, signal guide and settings; only the retrieved guidance differs.
    for label, enabled in (("with guidance", True), ("without guidance", False)):
        guidance = knowledge(args.bundle, settings, enabled=enabled)
        triage = Triage(model=model, knowledge=guidance.reader, corpus=guidance.corpus)
        batch = triage.run(report, case_ids=case_ids, guide=guide)
        print(f"\n{label}: {guidance.note}")
        _print_results(_grade_all(golden, list(batch.records)))
    print("\nCode checks only. Read the drafts to judge reasoning quality (design plan section 5).")
    return 0


def _signal_guide(
    settings: Settings, model: AssessmentModel, report: BaselineReport
) -> SignalGuide:
    """The loaded batch's guide when it matches this file, so reruns differ only per case."""
    migrate(settings.sqlite_path)
    store = AssessmentStore(settings.sqlite_path)
    stored = store.current_batch()
    if stored is not None and stored.referral_fingerprint == report.batch.fingerprint:
        guide = store.signal_guide(stored.info.batch_id)
        if guide is not None:
            return guide
    print("No loaded signal guide for this file; writing one for this evaluation.")
    return write_signal_guide(model, BatchSignals(report.batch).facts(), store.guide_notes())


def _counterfactuals(
    args: argparse.Namespace,
    settings: Settings,
    model: AssessmentModel,
    csv_path: Path,
    guide: SignalGuide,
) -> int:
    guidance = knowledge(args.bundle, settings, enabled=True)
    triage = Triage(model=model, knowledge=guidance.reader, corpus=guidance.corpus)
    items = load_counterfactuals(args.counterfactuals)
    results = run_counterfactuals(triage, csv_path, items, guide)
    print(f"\nCounterfactuals ({guidance.note})")
    print("| Change | Expect | Risk before -> after | Strongest thread before -> after | Result |")
    print("|---|---|---|---|---|")
    for result in results:
        changes = ", ".join(f"{k}={v}" for k, v in result.item.changes.items())
        before, after = result.base.summary.risk_level, result.variant.summary.risk_level
        print(
            f"| {result.item.case_id}: {changes} | {result.item.expect} | "
            f"{before.value} -> {after.value} | "
            f"{strongest_thread(result.base)} -> {strongest_thread(result.variant)} | "
            f"{'pass' if result.passed else 'MISS'} |"
        )
    print(f"\nPassed {sum(r.passed for r in results)}/{len(results)}")
    for result in results:
        draft = result.variant.draft
        if draft is None:
            continue
        print(f"\n{result.item.id}: {draft.takeaway}")
        for thread in draft.concern_threads:
            print(f"  - [{thread.strength.value}] {thread.title}: {', '.join(thread.signals)}")
    return 0


def _consistency(
    args: argparse.Namespace,
    settings: Settings,
    model: AssessmentModel,
    report: BaselineReport,
    golden: list[GoldenCase],
    guide: SignalGuide,
) -> int:
    guidance = knowledge(args.bundle, settings, enabled=True)
    triage = Triage(model=model, knowledge=guidance.reader, corpus=guidance.corpus)
    case_ids = [case.case_id for case in golden]
    runs: dict[str, list[AssessmentRecord]] = {case_id: [] for case_id in case_ids}
    for number in range(1, args.runs + 1):
        for record in triage.run(report, case_ids=case_ids, guide=guide).records:
            runs[record.summary.ref.case_id].append(record)
        print(f"run {number} of {args.runs} done")
    results = [consistency(case, runs[case.case_id]) for case in golden]
    print(f"\n{args.runs} runs, same model, prompt and evidence ({guidance.note})")
    for result in results:
        print(
            f"  {result.case_id:<8} risk {'/'.join(result.risks):<26} "
            f"call {'/'.join(result.calls):<70} golden {result.passed}/{args.runs}"
        )
        for miss in result.misses:
            print(f"           - {miss}")
    total = len(results)
    print(f"Same risk level in every run: {sum(r.same_risk for r in results)}/{total}")
    print(f"Same triage call in every run: {sum(r.same_call for r in results)}/{total}")
    print(f"Golden checks passed: {sum(r.passed for r in results)}/{total * args.runs}")
    return 0


def _grade_loaded_batch(settings: Settings, golden: list[GoldenCase]) -> int:
    migrate(settings.sqlite_path)
    store = AssessmentStore(settings.sqlite_path)
    stored = store.current_batch()
    if stored is None:
        print("No assessment batch is loaded. Run load-replay or assess first.", file=sys.stderr)
        return 1
    print(f"Batch {stored.info.batch_id} ({stored.info.provenance.value}, {stored.info.model})")
    records = store.current_records(stored.info.batch_id)
    _print_results(_grade_all(golden, records))
    _print_summary(records)
    return 0


def _print_summary(records: list[AssessmentRecord]) -> None:
    """How the AI used each signal, its concern threads, and the simple counting rule beside it
    (an evaluation baseline only; it never sets a lane)."""
    drafts = [r for r in records if r.draft is not None]
    print("\nRisk:", dict(Counter(r.summary.risk_level.value for r in records)))
    print("Lanes:", dict(Counter(r.lane.value for r in records)))
    print("Holds:", dict(Counter(h.code.value for r in records for h in r.holds)))
    strongest = Counter(
        min((t.strength.value for t in r.draft.concern_threads), key=_strength_rank)
        for r in drafts
        if r.draft and r.draft.concern_threads
    )
    print("Strongest thread:", dict(strongest))
    agree = sum(r.rule_comparison.agrees for r in records)
    print(f"Simple counting rule agrees on {agree}/{len(records)}; differences:")
    for r in records:
        if not r.rule_comparison.agrees:
            print(
                f"  {r.summary.ref.case_id}: AI {r.summary.risk_level.value}, "
                f"counting rule {r.rule_comparison.baseline_risk.value}"
            )
    print("\n| Signal | Drives | Supports | Discounted | Not weighed |")
    print("|---|---:|---:|---:|---:|")
    for signal in SIGNALS:
        uses = Counter(
            next((w.weight.value for w in r.draft.signal_weighting if w.signal == signal), "none")
            for r in drafts
            if r.draft
        )
        print(
            f"| {signal.value} | {uses[SignalWeight.DRIVES_CALL.value]} | "
            f"{uses[SignalWeight.SUPPORTS.value]} | {uses[SignalWeight.DISCOUNTED.value]} | "
            f"{uses['none']} |"
        )


def _strength_rank(value: str) -> int:
    return ["strong", "moderate", "weak"].index(value)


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
