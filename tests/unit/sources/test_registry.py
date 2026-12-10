from __future__ import annotations

import pytest

from investigator.contracts.common import KnownReasonCode, SourceKind, SourceStatus
from investigator.sources import DuplicateSourceError, UnknownSourceError, default_source_registry


def test_default_sources_and_why_each_is_unavailable() -> None:
    sources = {source.source_id: source for source in default_source_registry().list()}

    assert list(sources) == [
        "referral_csv",
        "investigator_upload",
        "payments",
        "policy",
        "investigation_history",
    ]
    assert sources["referral_csv"].status is SourceStatus.AVAILABLE
    assert sources["referral_csv"].reason_code is None
    assert sources["investigator_upload"].reason_code == KnownReasonCode.NOT_SUPPLIED
    for source_id in ("payments", "policy", "investigation_history"):
        assert sources[source_id].status is SourceStatus.UNAVAILABLE
        assert sources[source_id].reason_code == KnownReasonCode.NOT_CONNECTED


def test_public_guidance_is_left_for_pr_5() -> None:
    kinds = {source.kind for source in default_source_registry().list()}

    assert SourceKind.PUBLIC_GUIDANCE not in kinds


def test_display_names_match_the_contract_examples() -> None:
    registry = default_source_registry()

    assert registry.get("referral_csv").display_name == "Referral file"
    assert registry.get("investigator_upload").display_name == "Investigator uploads"
    assert registry.get("payments").display_name == "Payment records"


def test_features_extend_the_registry_without_changing_it() -> None:
    registry = default_source_registry()
    guidance = registry.get("payments").model_copy(
        update={"source_id": "public_guidance", "kind": SourceKind.PUBLIC_GUIDANCE}
    )

    extended = registry.with_source(guidance)

    assert extended.get("public_guidance") == guidance
    with pytest.raises(UnknownSourceError):
        registry.get("public_guidance")
    with pytest.raises(DuplicateSourceError, match="payments"):
        registry.with_source(registry.get("payments"))
