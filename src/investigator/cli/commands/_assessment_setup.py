"""Shared setup for the assessment commands. The leading underscore keeps it out of discovery."""

from __future__ import annotations

import sys
from pathlib import Path

from investigator.assessments.model import OpenAIAssessmentModel
from investigator.config import Settings
from investigator.knowledge.bundle import BundleError, CorpusFingerprint, load_bundle
from investigator.knowledge.connect import KnowledgeConnection, connect_knowledge
from investigator.referrals import ReferralBatch, ReferralBatchError, load_referral_csv

BLOCKED_WITHOUT_MODEL = (
    "Blocked: set OPENAI_API_KEY and OPENAI_MODEL to generate AI assessments. "
    "Without them, load the committed replay with `python -m investigator load-replay`."
)


def live_model(settings: Settings) -> OpenAIAssessmentModel | None:
    api_key = settings.openai_api_key()
    if api_key is None or settings.openai_model is None:
        return None
    return OpenAIAssessmentModel(api_key=api_key, model=settings.openai_model)


def read_referrals(path: Path) -> ReferralBatch | None:
    try:
        return load_referral_csv(path)
    except ReferralBatchError as exc:
        print(f"Cannot use referral file {path}: {exc}", file=sys.stderr)
        return None


def bundle_corpus(bundle_dir: Path) -> CorpusFingerprint | None:
    try:
        return load_bundle(bundle_dir).fingerprint
    except BundleError:
        return None


def knowledge(bundle_dir: Path, settings: Settings, *, enabled: bool) -> KnowledgeConnection:
    if not enabled:
        return KnowledgeConnection(None, None, "Public guidance off (--no-guidance).")
    # Batch runs allow more embedding retries; the SDK backs off between them on rate limits.
    return connect_knowledge(settings.openai_api_key(), bundle_dir, max_retries=3)
