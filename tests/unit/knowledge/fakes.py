"""Deterministic test doubles for knowledge retrieval. Their vectors are fixtures, not model output:
each dimension counts words from one concept, so paraphrases land near the passage they mean."""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

from investigator.knowledge.embeddings import EmbeddingUnavailableError
from tests.support import REPO_ROOT

FIXTURE_BUNDLE = REPO_ROOT / "tests" / "fixtures" / "knowledge"
REAL_BUNDLE = REPO_ROOT / "data" / "knowledge"

FAKE_MODEL = "fixture-concept-embedder"
CONCEPTS: tuple[frozenset[str], ...] = (
    frozenset({"duplicate", "twice", "double"}),
    frozenset({"corrected", "void", "reverse", "resubmitted", "reversal"}),
    frozenset({"hours", "volumes", "volume"}),
    frozenset({"travel", "distance", "miles"}),
    frozenset({"residential", "assisted", "residents"}),
    frozenset({"caregiver", "family", "relative"}),
    frozenset({"weekend", "saturday", "sunday"}),
)
# The last dimension marks text with no known concept, so unrelated queries score zero.
DIMENSIONS = len(CONCEPTS) + 1


def concept_vector(text: str) -> list[float]:
    words = set(re.findall(r"[a-z]+", text.lower()))
    vector = [float(len(words & concept)) for concept in CONCEPTS]
    vector.append(0.0 if any(vector) else 1.0)
    return vector


class FakeEmbedder:
    model = FAKE_MODEL
    dimensions = DIMENSIONS

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [concept_vector(text) for text in texts]


class FailingEmbedder(FakeEmbedder):
    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        raise EmbeddingUnavailableError("APITimeoutError")


def copy_bundle(source: Path, target: Path) -> Path:
    target.mkdir(parents=True, exist_ok=True)
    for path in source.glob("*.json"):
        (target / path.name).write_bytes(path.read_bytes())
    return target
