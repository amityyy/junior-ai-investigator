"""The replay: a committed file of validated drafts that reviewers open without a model key.
Loading checks one draft per case, matching versions and resolvable citations, or refuses."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Literal

from pydantic import ValidationError

from investigator.assessments.build import DRAFT_SCHEMA_VERSION
from investigator.assessments.evidence_pack import build_pack
from investigator.assessments.playbook import PLAYBOOK_VERSION
from investigator.assessments.prompt import PROMPT_VERSION
from investigator.assessments.store import AssessmentStore
from investigator.assessments.validation import DraftRejectedError, check_draft
from investigator.contracts.assessment_detail import AssessmentRecord
from investigator.contracts.assessments import AssessmentBatchInfo, AssessmentKind, BatchProvenance
from investigator.contracts.citations import CitationKind, CitationRef
from investigator.contracts.common import ContractModel
from investigator.knowledge.bundle import CorpusFingerprint
from investigator.referrals.models import ReferralBatch
from investigator.rules import evaluate_batch

DEFAULT_REPLAY_PATH = Path("data") / "assessments" / "replay.json"
_EDITORIALLY_REVIEWED_PROMPT = "2026-12-09.3"
REGENERATE_HINT = (
    "Regenerate it with `python -m investigator assess --export` (needs OPENAI_API_KEY, "
    "OPENAI_MODEL and a loaded knowledge base at DATABASE_URL)."
)


class ReplayFile(ContractModel):
    format_version: Literal[1] = 1
    editorial_review: Literal["peer_delta"] | None = None
    batch: AssessmentBatchInfo
    records: list[AssessmentRecord]


class ReplayError(ValueError):
    def __init__(self, issues: list[str]) -> None:
        super().__init__("; ".join(issues))
        self.issues = issues


def write_replay(path: Path, info: AssessmentBatchInfo, records: list[AssessmentRecord]) -> Path:
    replay = ReplayFile(
        batch=info.model_copy(update={"provenance": BatchProvenance.REPLAY}), records=records
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(replay.model_dump_json(indent=1) + "\n", encoding="utf-8", newline="\n")
    return path


def read_replay(path: Path) -> ReplayFile:
    if not path.is_file():
        raise ReplayError([f"no replay at {path}. {REGENERATE_HINT}"])
    try:
        return ReplayFile.model_validate_json(path.read_text(encoding="utf-8"))
    except ValidationError as exc:
        raise ReplayError([f"{path} is not a valid replay ({exc.error_count()} errors)"]) from None


def check_replay(
    replay: ReplayFile, referrals: ReferralBatch, corpus: CorpusFingerprint | None
) -> list[str]:
    """Every reason the replay cannot be shown as-is; empty when it is safe to load."""
    issues: list[str] = []
    info = replay.batch
    if info.provenance is not BatchProvenance.REPLAY:
        issues.append(f"batch provenance is {info.provenance.value}, not replay")
    counts = Counter(record.summary.ref.case_id for record in replay.records)
    expected = {referral.case_id for referral in referrals.referrals}
    if missing := sorted(expected - set(counts)):
        issues.append(f"no draft for {len(missing)} case(s): {', '.join(missing[:5])}")
    if extra := sorted(set(counts) - expected):
        issues.append(f"drafts for cases not in the referral file: {', '.join(extra[:5])}")
    if repeated := sorted(case_id for case_id, n in counts.items() if n > 1):
        issues.append(f"more than one draft for: {', '.join(repeated[:5])}")
    drafts = sum(r.summary.ref.kind is AssessmentKind.AI_DRAFT for r in replay.records)
    if (drafts, len(replay.records) - drafts) != (
        info.ai_draft_count,
        info.rules_only_fallback_count,
    ):
        issues.append("the batch counts do not match its drafts and fallbacks")
    versions = {r.versions for r in replay.records}
    if len(versions) > 1:
        issues.append("drafts in one replay were made with different versions")
    # The reviewed demo keeps its original prompt provenance and is rechecked below.
    prompt_version = _EDITORIALLY_REVIEWED_PROMPT if replay.editorial_review else PROMPT_VERSION
    for v in versions:
        stale = [
            name
            for name, saved, current in (
                ("referral data", v.referral_fingerprint, referrals.fingerprint),
                ("prompt", v.prompt_version, prompt_version),
                ("draft schema", v.draft_schema_version, DRAFT_SCHEMA_VERSION),
                ("playbook", v.playbook_version, PLAYBOOK_VERSION),
                (
                    "knowledge corpus",
                    v.knowledge_corpus_sha256,
                    corpus.corpus_sha256 if corpus else None,
                ),
            )
            if saved != current
        ]
        if stale:
            issues.append(f"the replay is out of date: {', '.join(stale)} changed")
    for record in replay.records:
        issues += _unresolved(record, referrals)
    if replay.editorial_review and not issues:
        report = evaluate_batch(referrals)
        for record in replay.records:
            if record.draft is None:
                continue
            case_id = record.summary.ref.case_id
            pack = build_pack(report.get(case_id), ())
            try:
                check_draft(record.draft, pack, record.guidance)
            except DraftRejectedError as exc:
                issues.append(f"{case_id}: editorial replay did not pass current checks: {exc}")
    return issues


def load_replay(
    path: Path,
    referrals: ReferralBatch,
    store: AssessmentStore,
    *,
    corpus: CorpusFingerprint | None,
) -> AssessmentBatchInfo:
    replay = read_replay(path)
    issues = check_replay(replay, referrals, corpus)
    if issues:
        raise ReplayError([*issues, REGENERATE_HINT])
    store.save_batch(replay.batch, replay.records, referral_fingerprint=referrals.fingerprint)
    return replay.batch


def _unresolved(record: AssessmentRecord, referrals: ReferralBatch) -> list[str]:
    case_id = record.summary.ref.case_id
    passages = {passage.citation_id for passage in record.guidance.passages}
    citations: list[CitationRef] = [
        *record.summary.citations,
        *(ref for step in record.steps for ref in step.evidence),
        *(ref for finding in record.findings for ref in finding.evidence),
    ]
    problems = []
    for citation in citations:
        if citation.kind is CitationKind.PUBLIC_GUIDANCE:
            ok = citation.citation_id in passages
        elif citation.kind is CitationKind.CASE_EVIDENCE:
            ok = citation.case_id == case_id and _field_exists(referrals, citation)
        else:
            ok = False
        if not ok:
            problems.append(f"{case_id}: citation {citation.citation_id} does not resolve")
    return problems


def _field_exists(referrals: ReferralBatch, citation: CitationRef) -> bool:
    case_id, field = citation.citation_id.split(":")[1:3]
    try:
        referral = referrals.get(case_id)
    except LookupError:
        return False
    return any(name.value == field for name in referral.fields)
