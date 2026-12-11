"""The per-case output schema. Citation and signal fields become enums of this case's real IDs,
so the model cannot write an ID that does not exist; the code checks still run afterwards."""

from __future__ import annotations

import copy
from typing import Any

from openai.lib._pydantic import to_strict_json_schema

from investigator.contracts.assessment_detail import AssessmentDraft

# Built once: the strict schema the provider expects for AssessmentDraft.
_BASE: dict[str, Any] = to_strict_json_schema(AssessmentDraft)
# An enum cannot be empty; with no passages retrieved this placeholder fails validation.
NO_PASSAGES = "K:no-passage-retrieved"

_EVIDENCE_LISTS = (
    ("DraftSignalWeighting", "evidence_ids"),
    ("DraftConcernThread", "evidence_ids"),
    ("DraftHypothesis", "evidence_for"),
    ("DraftHypothesis", "evidence_against"),
    ("DraftArgument", "evidence_ids"),
    ("DraftFinding", "evidence_ids"),
    ("DraftStep", "evidence_ids"),
)
_PASSAGE_LISTS = (("DraftHypothesis", "guidance_ids"), ("DraftStep", "guidance_ids"))


def constrained_schema(
    evidence_ids: tuple[str, ...], passage_ids: tuple[str, ...], signals: tuple[str, ...]
) -> dict[str, Any]:
    schema = copy.deepcopy(_BASE)
    defs = schema["$defs"]
    evidence = {"type": "string", "enum": list(evidence_ids)}
    passages = {"type": "string", "enum": list(passage_ids) or [NO_PASSAGES]}
    for model, field in _EVIDENCE_LISTS:
        defs[model]["properties"][field]["items"] = evidence
    for model, field in _PASSAGE_LISTS:
        defs[model]["properties"][field]["items"] = passages
    defs["DraftGuidanceLink"]["properties"]["observation_id"] = evidence
    defs["DraftGuidanceLink"]["properties"]["passage_id"] = passages
    defs["DraftSignalWeighting"]["properties"]["signal"] = {"type": "string", "enum": list(signals)}
    defs["DraftConcernThread"]["properties"]["signals"]["items"] = {
        "type": "string",
        "enum": list(signals),
    }
    return schema
