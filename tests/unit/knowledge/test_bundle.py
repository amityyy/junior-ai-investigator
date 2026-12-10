from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from investigator.contracts.knowledge import CardKind
from investigator.knowledge.bundle import (
    CARDS_FILE,
    EMBEDDINGS_FILE,
    PASSAGES_FILE,
    SIGNAL_FIELDS,
    BundleError,
    load_bundle,
)
from tests.unit.knowledge.fakes import FAKE_MODEL, FIXTURE_BUNDLE, REAL_BUNDLE, copy_bundle


def _edit(directory: Path, name: str, change: Callable[[Any], None]) -> None:
    path = directory / name
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def _issues(directory: Path) -> str:
    with pytest.raises(BundleError) as error:
        load_bundle(directory)
    return "\n".join(error.value.issues)


def test_the_fixture_bundle_loads_with_its_embedding_space() -> None:
    bundle = load_bundle(FIXTURE_BUNDLE)

    assert bundle.fingerprint.bundle_version == "fixture-1"
    assert bundle.fingerprint.embedding_model == FAKE_MODEL
    assert set(bundle.vectors) == {p.passage_id for p in bundle.passages}


def test_the_real_bundle_holds_only_public_federal_sources() -> None:
    bundle = load_bundle(REAL_BUNDLE)

    hosts = {source.url.host for source in bundle.manifest.sources}
    assert hosts == {"www.cms.gov", "oig.hhs.gov", "acl.gov", "www.govinfo.gov"}
    assert len(bundle.manifest.sources) == 7
    assert all(source.scope for source in bundle.manifest.sources)


def test_the_real_bundle_has_a_card_for_every_signal_and_five_schemes() -> None:
    bundle = load_bundle(REAL_BUNDLE)

    signal_cards = [card for card in bundle.cards if card.kind is CardKind.SIGNAL]
    assert len(SIGNAL_FIELDS) == 10
    assert {card.signals[0] for card in signal_cards} == SIGNAL_FIELDS
    assert len(signal_cards) == len(SIGNAL_FIELDS)
    assert sum(card.kind is CardKind.SCHEME for card in bundle.cards) == 5


def test_a_card_naming_something_other_than_a_referral_signal_is_rejected(
    tmp_path: Path,
) -> None:
    copy = copy_bundle(FIXTURE_BUNDLE, tmp_path / "bundle")
    _edit(copy, CARDS_FILE, lambda cards: cards[1].update(signals=["claim_amount_usd"]))

    assert "names claim_amount_usd, which is not a referral signal" in _issues(copy)


def test_the_real_bundle_never_ships_fixture_vectors_or_case_data() -> None:
    bundle = load_bundle(REAL_BUNDLE)
    corpus_text = "".join(path.read_text("utf-8") for path in REAL_BUNDLE.glob("*.json"))

    assert bundle.fingerprint.embedding_model != FAKE_MODEL
    assert not re.search(r"\bC1\d{3}\b|LTC-\d+", corpus_text)


def test_the_real_bundle_ships_real_embeddings_and_a_calibrated_cutoff() -> None:
    bundle = load_bundle(REAL_BUNDLE)

    assert (bundle.fingerprint.embedding_model, bundle.fingerprint.embedding_dimensions) == (
        "text-embedding-3-small",
        1536,
    )
    assert set(bundle.vectors) == {passage.passage_id for passage in bundle.passages}
    assert bundle.manifest.retrieval.calibrated


def test_the_fingerprint_changes_when_any_card_changes(tmp_path: Path) -> None:
    original = load_bundle(FIXTURE_BUNDLE).fingerprint
    copy = copy_bundle(FIXTURE_BUNDLE, tmp_path / "bundle")
    _edit(copy, CARDS_FILE, lambda cards: cards[0].update(title="Edited title"))

    assert load_bundle(copy).fingerprint.corpus_sha256 != original.corpus_sha256


def test_edited_text_without_a_new_hash_is_rejected(tmp_path: Path) -> None:
    copy = copy_bundle(FIXTURE_BUNDLE, tmp_path / "bundle")
    _edit(copy, PASSAGES_FILE, lambda passages: passages[0].update(text="Changed text."))

    issues = _issues(copy)

    assert "fx-duplicate-payment content_sha256 does not match its text" in issues
    assert "embedding for fx-duplicate-payment was built from different text" not in issues


def test_a_card_citing_an_unknown_passage_is_rejected(tmp_path: Path) -> None:
    copy = copy_bundle(FIXTURE_BUNDLE, tmp_path / "bundle")
    _edit(copy, CARDS_FILE, lambda cards: cards[0]["fields"][0].update(passage_ids=["missing-x"]))

    assert "card-signal-fx-duplicate cites unknown passage missing-x" in _issues(copy)


def test_a_source_backed_field_without_a_citation_is_rejected(tmp_path: Path) -> None:
    copy = copy_bundle(FIXTURE_BUNDLE, tmp_path / "bundle")
    _edit(copy, CARDS_FILE, lambda cards: cards[0]["fields"][0].update(passage_ids=[]))

    assert "must cite a passage" in _issues(copy)


def test_a_card_missing_a_required_field_is_rejected(tmp_path: Path) -> None:
    copy = copy_bundle(FIXTURE_BUNDLE, tmp_path / "bundle")
    _edit(copy, CARDS_FILE, lambda cards: cards[0]["fields"].pop())

    assert "card-signal-fx-duplicate fields must be" in _issues(copy)


def test_duplicate_ids_and_unknown_sources_are_rejected(tmp_path: Path) -> None:
    copy = copy_bundle(FIXTURE_BUNDLE, tmp_path / "bundle")

    def corrupt(passages: list[dict[str, Any]]) -> None:
        passages[1]["passage_id"] = passages[0]["passage_id"]
        passages[2]["source_id"] = "unknown_source"

    _edit(copy, PASSAGES_FILE, corrupt)
    issues = _issues(copy)

    assert "duplicate passage ID fx-duplicate-payment" in issues
    assert "names unknown source unknown_source" in issues


def test_embeddings_must_cover_every_passage_with_the_declared_dimensions(tmp_path: Path) -> None:
    copy = copy_bundle(FIXTURE_BUNDLE, tmp_path / "bundle")

    def corrupt(embeddings: dict[str, Any]) -> None:
        embeddings["vectors"].pop()
        embeddings["vectors"][0]["vector"] = [0.0, 1.0]

    _edit(copy, EMBEDDINGS_FILE, corrupt)
    issues = _issues(copy)

    assert "has no embedding" in issues
    assert "has 2 dimensions" in issues


def test_a_declared_embedding_space_needs_its_embeddings_file(tmp_path: Path) -> None:
    copy = copy_bundle(FIXTURE_BUNDLE, tmp_path / "bundle")
    (copy / EMBEDDINGS_FILE).unlink()

    assert f"{EMBEDDINGS_FILE} is missing" in _issues(copy)


def test_a_missing_file_is_named(tmp_path: Path) -> None:
    copy = copy_bundle(FIXTURE_BUNDLE, tmp_path / "bundle")
    (copy / CARDS_FILE).unlink()

    assert _issues(copy) == f"missing {CARDS_FILE}"
