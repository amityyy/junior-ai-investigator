"""Knowledge test fixtures."""

from __future__ import annotations

import pytest

from investigator.knowledge.bundle import KnowledgeBundle, load_bundle
from tests.unit.knowledge.fakes import FIXTURE_BUNDLE


@pytest.fixture
def fixture_bundle() -> KnowledgeBundle:
    return load_bundle(FIXTURE_BUNDLE)
