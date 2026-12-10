"""Shared setup for the assessment commands. The leading underscore keeps it out of discovery."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

from investigator.assessments.model import OpenAIAssessmentModel
from investigator.config import Settings
from investigator.knowledge.bundle import BundleError, CorpusFingerprint, load_bundle
from investigator.knowledge.embeddings import query_embedder_for
from investigator.knowledge.postgres import open_postgres_reader
from investigator.knowledge.reader import KnowledgeReader
from investigator.knowledge.settings import KnowledgeSettings
from investigator.referrals import ReferralBatch, ReferralBatchError, load_referral_csv

BLOCKED_WITHOUT_MODEL = (
    "Blocked: set OPENAI_API_KEY and OPENAI_MODEL to generate AI assessments. "
    "Without them, load the committed replay with `python -m investigator load-replay`."
)


@dataclass(frozen=True, slots=True)
class Knowledge:
    reader: KnowledgeReader | None
    corpus: CorpusFingerprint | None
    note: str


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


def knowledge(bundle_dir: Path, settings: Settings, *, enabled: bool) -> Knowledge:
    """The guidance reader, or None with a note saying why guidance will be unavailable."""
    if not enabled:
        return Knowledge(None, None, "Public guidance off (--no-guidance).")
    database_url = KnowledgeSettings.from_env().database_url
    if database_url is None:
        return Knowledge(None, None, "Public guidance not connected: DATABASE_URL is not set.")
    try:
        bundle = load_bundle(bundle_dir)
    except BundleError as exc:
        return Knowledge(None, None, f"Public guidance not connected: {exc}")
    # Batch runs allow more embedding retries; the SDK backs off between them on rate limits.
    embedder = query_embedder_for(bundle.fingerprint, settings.openai_api_key(), max_retries=3)
    reader = open_postgres_reader(database_url, bundle, embedder=embedder)
    return Knowledge(
        reader, bundle.fingerprint, f"Public guidance: {bundle.fingerprint.describe()}"
    )
