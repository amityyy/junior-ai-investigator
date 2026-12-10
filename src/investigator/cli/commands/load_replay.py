"""``load-replay``: check the committed replay and make it the current batch. Needs no model key."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from investigator.assessments.replay import DEFAULT_REPLAY_PATH, ReplayError, load_replay
from investigator.assessments.store import AssessmentStore
from investigator.cli.commands._assessment_setup import bundle_corpus, read_referrals
from investigator.config import Settings
from investigator.knowledge.settings import DEFAULT_BUNDLE_DIR
from investigator.referrals import ReferralSettings
from investigator.storage.sqlite import migrate


def register(subparsers: Any) -> None:
    parser: argparse.ArgumentParser = subparsers.add_parser(
        "load-replay",
        help="Verify the saved AI drafts and load them so the app opens without a model key.",
    )
    parser.add_argument("--file", type=Path, default=DEFAULT_REPLAY_PATH)
    parser.add_argument("--input", type=Path, default=None, help="Referral CSV.")
    parser.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE_DIR)
    parser.set_defaults(handler=run)


def run(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    referrals = read_referrals(args.input or ReferralSettings.from_env().csv_path)
    if referrals is None:
        return 1
    migrate(settings.sqlite_path)
    try:
        info = load_replay(
            args.file,
            referrals,
            AssessmentStore(settings.sqlite_path),
            corpus=bundle_corpus(args.bundle),
        )
    except ReplayError as exc:
        print("Cannot load the replay:", file=sys.stderr)
        for issue in exc.issues:
            print(f"  - {issue}", file=sys.stderr)
        return 1
    print(
        f"Loaded {info.batch_id} ({info.provenance.value}): {info.ai_draft_count} AI drafts, "
        f"{info.rules_only_fallback_count} rules-only fallbacks, model {info.model}."
    )
    return 0
