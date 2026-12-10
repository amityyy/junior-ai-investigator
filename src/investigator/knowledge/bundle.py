"""The versioned public-guidance bundle in ``data/knowledge``: sources, passages, cards and
precomputed embeddings. Loading it validates everything and never calls a model."""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, TypeVar

from pydantic import Field, StringConstraints, TypeAdapter, ValidationError

from investigator.contracts.common import CareSetting, ContractModel, SourceId
from investigator.contracts.knowledge import (
    CardKind,
    KnowledgeCard,
    KnowledgeId,
    KnowledgeSource,
    KnowledgeTopic,
    Sha256Hex,
    ShortText,
)
from investigator.referrals.schema import FIELD_SPECS, ValueKind

MANIFEST_FILE = "manifest.json"
PASSAGES_FILE = "passages.json"
CARDS_FILE = "cards.json"
EMBEDDINGS_FILE = "embeddings.json"

# Cards describe the CSV's signal columns, not the case attributes (keys, date, state, amount).
_ATTRIBUTE_KINDS = {
    ValueKind.KEY,
    ValueKind.DATE,
    ValueKind.CARE_TYPE,
    ValueKind.STATE,
    ValueKind.AMOUNT,
}
SIGNAL_FIELDS = frozenset(
    spec.field.value for spec in FIELD_SPECS.values() if spec.kind not in _ATTRIBUTE_KINDS
)

SIGNAL_CARD_FIELDS = frozenset(
    {
        "indicates",
        "legitimate_explanations",
        "care_setting_differences",
        "verifying_records",
        "combinations",
        "limits",
    }
)
SCHEME_CARD_FIELDS = frozenset(
    {"how_it_works", "signals_together", "look_alikes", "confirming_evidence", "records_to_request"}
)

ModelName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$")]
M = TypeVar("M")


class BundleError(ValueError):
    """The bundle is missing, malformed or inconsistent. ``issues`` lists every problem found."""

    def __init__(self, issues: list[str]) -> None:
        self.issues = issues
        super().__init__("; ".join(issues))


class RetrievalThresholds(ContractModel):
    """Cutoffs a hit must reach. ``calibrated`` stays false until tuned on held-out queries."""

    min_keyword_rank: Annotated[float, Field(ge=0)] = 0.0
    min_cosine_similarity: Annotated[float, Field(ge=-1, le=1)]
    calibrated: bool = False


class EmbeddingInfo(ContractModel):
    model: ModelName
    dimensions: Annotated[int, Field(ge=2, le=4096)]


class BundleManifest(ContractModel):
    bundle_version: ShortText
    description: Annotated[str, StringConstraints(min_length=1, max_length=600)]
    sources: list[KnowledgeSource] = Field(min_length=1)
    retrieval: RetrievalThresholds
    embedding: EmbeddingInfo | None = None


class BundlePassage(ContractModel):
    passage_id: KnowledgeId
    source_id: SourceId
    locator: ShortText
    heading: ShortText | None = None
    text: Annotated[str, StringConstraints(min_length=1, max_length=2000)]
    topics: list[KnowledgeTopic] = Field(min_length=1, max_length=8)
    care_settings: list[CareSetting] = Field(default_factory=list, max_length=3)
    content_sha256: Sha256Hex


class PassageVector(ContractModel):
    passage_id: KnowledgeId
    content_sha256: Sha256Hex
    vector: list[float] = Field(min_length=2, max_length=4096)


class EmbeddingsFile(ContractModel):
    model: ModelName
    dimensions: Annotated[int, Field(ge=2, le=4096)]
    vectors: list[PassageVector]


@dataclass(frozen=True, slots=True)
class CorpusFingerprint:
    """Identifies exactly which corpus and embedding space a database holds."""

    bundle_version: str
    corpus_sha256: str
    embedding_model: str | None
    embedding_dimensions: int | None

    def describe(self) -> str:
        space = (
            f"{self.embedding_model} ({self.embedding_dimensions} dims)"
            if self.embedding_model
            else "no embeddings (keyword only)"
        )
        return f"bundle {self.bundle_version}, corpus {self.corpus_sha256[:12]}, {space}"


@dataclass(frozen=True, slots=True)
class KnowledgeBundle:
    manifest: BundleManifest
    passages: tuple[BundlePassage, ...]
    cards: tuple[KnowledgeCard, ...]
    vectors: dict[str, list[float]]
    fingerprint: CorpusFingerprint

    @property
    def has_embeddings(self) -> bool:
        return self.manifest.embedding is not None

    def sources_by_id(self) -> dict[str, KnowledgeSource]:
        return {source.source_id: source for source in self.manifest.sources}


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_bundle(directory: Path) -> KnowledgeBundle:
    """Read and cross-check a bundle directory, or raise ``BundleError`` listing every issue."""
    if not directory.is_dir():
        raise BundleError([f"{directory} is not a directory"])
    manifest = _read_model(directory / MANIFEST_FILE, TypeAdapter(BundleManifest))
    passages = _read_model(directory / PASSAGES_FILE, TypeAdapter(list[BundlePassage]))
    cards = _read_model(directory / CARDS_FILE, TypeAdapter(list[KnowledgeCard]))
    embeddings_path = directory / EMBEDDINGS_FILE
    embeddings = (
        _read_model(embeddings_path, TypeAdapter(EmbeddingsFile))
        if embeddings_path.exists()
        else None
    )

    issues = _cross_check(manifest, passages, cards)
    issues += _check_embeddings(manifest, passages, embeddings)
    if issues:
        raise BundleError(issues)
    vectors = {item.passage_id: item.vector for item in embeddings.vectors} if embeddings else {}
    return KnowledgeBundle(
        manifest=manifest,
        passages=tuple(passages),
        cards=tuple(cards),
        vectors=vectors,
        fingerprint=_fingerprint(manifest, passages, cards, embeddings),
    )


def _read_model(path: Path, adapter: TypeAdapter[M]) -> M:
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise BundleError([f"missing {path.name}"]) from None
    try:
        return adapter.validate_json(raw)
    except ValidationError as exc:
        problems = [
            f"{path.name} {'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
            for error in exc.errors()
        ]
        raise BundleError(problems) from None


def _cross_check(
    manifest: BundleManifest, passages: list[BundlePassage], cards: list[KnowledgeCard]
) -> list[str]:
    source_ids = [source.source_id for source in manifest.sources]
    passage_ids = [passage.passage_id for passage in passages]
    card_ids = [card.card_id for card in cards]
    issues = _duplicates("source", source_ids)
    issues += _duplicates("passage", passage_ids)
    issues += _duplicates("card", card_ids)
    for shared in sorted(set(passage_ids) & set(card_ids)):
        issues.append(f"{shared} is both a passage and a card; K citations must be unambiguous")

    for passage in passages:
        if passage.source_id not in source_ids:
            issues.append(f"passage {passage.passage_id} names unknown source {passage.source_id}")
        if passage.content_sha256 != text_sha256(passage.text):
            issues.append(
                f"passage {passage.passage_id} content_sha256 does not match its text"
                f" (the text hashes to {text_sha256(passage.text)})"
            )
    for source_id in sorted(set(source_ids) - {p.source_id for p in passages}):
        issues.append(f"source {source_id} has no passages")

    known_passages = set(passage_ids)
    for card in cards:
        expected = SIGNAL_CARD_FIELDS if card.kind is CardKind.SIGNAL else SCHEME_CARD_FIELDS
        names = {item.name for item in card.fields}
        if names != expected:
            issues.append(
                f"card {card.card_id} fields must be {sorted(expected)}, found {sorted(names)}"
            )
        for missing in sorted(card.passage_ids() - known_passages):
            issues.append(f"card {card.card_id} cites unknown passage {missing}")
        for signal in sorted(set(card.signals) - SIGNAL_FIELDS):
            issues.append(f"card {card.card_id} names {signal}, which is not a referral signal")
    return issues


def _check_embeddings(
    manifest: BundleManifest, passages: list[BundlePassage], embeddings: EmbeddingsFile | None
) -> list[str]:
    info = manifest.embedding
    if info is None:
        if embeddings is not None:
            return [f"{EMBEDDINGS_FILE} is present but the manifest declares no embedding"]
        return []
    if embeddings is None:
        return [f"the manifest declares {info.model} embeddings but {EMBEDDINGS_FILE} is missing"]
    issues: list[str] = []
    if (embeddings.model, embeddings.dimensions) != (info.model, info.dimensions):
        issues.append(f"{EMBEDDINGS_FILE} model or dimensions differ from the manifest")
    issues += _duplicates("embedding", [item.passage_id for item in embeddings.vectors])
    by_id = {item.passage_id: item for item in embeddings.vectors}
    for passage in passages:
        entry = by_id.pop(passage.passage_id, None)
        if entry is None:
            issues.append(f"passage {passage.passage_id} has no embedding")
            continue
        if entry.content_sha256 != passage.content_sha256:
            issues.append(f"embedding for {passage.passage_id} was built from different text")
        if len(entry.vector) != info.dimensions:
            issues.append(f"embedding for {passage.passage_id} has {len(entry.vector)} dimensions")
        if not all(math.isfinite(x) for x in entry.vector) or not any(entry.vector):
            issues.append(f"embedding for {passage.passage_id} is not a usable vector")
    issues += [f"embedding for unknown passage {passage_id}" for passage_id in sorted(by_id)]
    return issues


def _duplicates(kind: str, ids: list[str]) -> list[str]:
    return [f"duplicate {kind} ID {item}" for item, n in sorted(Counter(ids).items()) if n > 1]


def _fingerprint(
    manifest: BundleManifest,
    passages: list[BundlePassage],
    cards: list[KnowledgeCard],
    embeddings: EmbeddingsFile | None,
) -> CorpusFingerprint:
    canonical: dict[str, Any] = {
        "manifest": manifest.model_dump(mode="json"),
        "passages": [item.model_dump(mode="json") for item in passages],
        "cards": [item.model_dump(mode="json") for item in cards],
        "embeddings": embeddings.model_dump(mode="json") if embeddings else None,
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    info = manifest.embedding
    return CorpusFingerprint(
        bundle_version=manifest.bundle_version,
        corpus_sha256=hashlib.sha256(encoded).hexdigest(),
        embedding_model=info.model if info else None,
        embedding_dimensions=info.dimensions if info else None,
    )
