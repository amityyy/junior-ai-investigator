"""``assess``: write the batch's signal guide, then prepare AI assessments for every case and
save both as the current batch. Investigators' notes on earlier guides are read first. Needs a
model key; without one it reports the run as blocked rather than inventing drafts."""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from investigator.assessments.guide_writer import GuideFailedError
from investigator.assessments.replay import DEFAULT_REPLAY_PATH, write_replay
from investigator.assessments.store import AssessmentStore
from investigator.assessments.triage import DEFAULT_CONCURRENCY, Triage
from investigator.cli.commands._assessment_setup import (
    BLOCKED_WITHOUT_MODEL,
    knowledge,
    live_model,
    read_referrals,
)
from investigator.config import Settings
from investigator.knowledge.settings import DEFAULT_BUNDLE_DIR
from investigator.referrals import ReferralSettings
from investigator.rules import evaluate_batch
from investigator.storage.sqlite import migrate


def register(subparsers: Any) -> None:
    parser: argparse.ArgumentParser = subparsers.add_parser(
        "assess",
        help="Retrieve guidance, ask the model for a checked draft per case, and save the batch.",
    )
    parser.add_argument("--input", type=Path, default=None, help="Referral CSV.")
    parser.add_argument("--cases", nargs="+", default=None, help="Only these case IDs.")
    parser.add_argument("--concurrency", type=int, default=DEFAULT_CONCURRENCY)
    parser.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE_DIR)
    parser.add_argument(
        "--no-guidance", action="store_true", help="Assess without public guidance."
    )
    parser.add_argument(
        "--export",
        nargs="?",
        type=Path,
        const=DEFAULT_REPLAY_PATH,
        default=None,
        help=f"Also write the replay file (default {DEFAULT_REPLAY_PATH}).",
    )
    parser.set_defaults(handler=run)


def run(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    model = live_model(settings)
    if model is None:
        print(BLOCKED_WITHOUT_MODEL, file=sys.stderr)
        return 1
    if args.export and args.cases:
        print("A replay must cover every case; drop --cases to export.", file=sys.stderr)
        return 2
    referrals = read_referrals(args.input or ReferralSettings.from_env().csv_path)
    if referrals is None:
        return 1
    guidance = knowledge(args.bundle, settings, enabled=not args.no_guidance)
    print(guidance.note)
    report = evaluate_batch(referrals)
    try:
        report_cases = [report.get(case_id) for case_id in args.cases or []]
    except LookupError as exc:
        print(f"Unknown case: {exc}", file=sys.stderr)
        return 2
    migrate(settings.sqlite_path)
    store = AssessmentStore(settings.sqlite_path)
    notes = store.guide_notes()
    triage = Triage(model=model, knowledge=guidance.reader, corpus=guidance.corpus)
    try:
        batch = triage.run(
            report,
            case_ids=[case.case_id for case in report_cases] or None,
            concurrency=args.concurrency,
            notes=notes,
        )
    except GuideFailedError as exc:
        print(f"The signal guide failed its checks ({exc.reason}); nothing was saved.")
        for problem in exc.problems[:8]:
            print(f"  - {problem}")
        return 1
    store.save_batch(
        batch.info, batch.records, referral_fingerprint=referrals.fingerprint, guide=batch.guide
    )
    info = batch.info
    primary = [s.signal for s in batch.guide.draft.signals if s.role.value == "primary"]
    print(
        f"Signal guide {batch.guide.guide_id} ({len(notes)} investigator notes read); "
        f"primary signals: {', '.join(primary)}."
    )
    print(
        f"Saved {info.batch_id}: {info.ai_draft_count} AI drafts, "
        f"{info.rules_only_fallback_count} rules-only fallbacks, model {model.name}."
    )
    reasons = Counter(r.summary.fallback_reason for r in batch.records if r.summary.fallback_reason)
    for reason, count in sorted(reasons.items()):
        print(f"  fallback {reason}: {count}")
    if args.export:
        path = write_replay(args.export, info, list(batch.records), batch.guide)
        print(f"Wrote replay {path}")
    return 0
