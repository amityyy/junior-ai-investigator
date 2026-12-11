"""Read-only tools the model may call during a case conversation. Every tool is bound to the
open case; none can choose a case ID, path, URL or query, and none can write anything."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from investigator.assessments.evidence_pack import CasePack
from investigator.contracts.common import (
    KnownReasonCode,
    SourceAvailability,
    SourceKind,
    SourceStatus,
)
from investigator.contracts.documents import DocumentPage
from investigator.contracts.knowledge import KnowledgePassage, KnowledgeSearchRequest
from investigator.documents.service import (
    CaseDocumentReader,
    DocumentNotFoundError,
    PageNotFoundError,
)
from investigator.knowledge.reader import KnowledgeReader

MAX_TOOL_ROUNDS = 3
MAX_TOOL_CALLS = 5

# Read-only by design: PR #6's review records are wired in through this provider.
ReviewContext = Callable[[str], dict[str, Any]]

_RECORD_SOURCES = {
    SourceKind.PAYMENTS.value,
    SourceKind.POLICY.value,
    SourceKind.INVESTIGATION_HISTORY.value,
}


def no_review_context(case_id: str) -> dict[str, Any]:
    return {"status": "unavailable", "reason": "review records are not connected yet"}


def _function(name: str, description: str, properties: dict[str, Any]) -> dict[str, Any]:
    # Strict function schemas: every property is required; optional ones allow null.
    return {
        "type": "function",
        "name": name,
        "description": description,
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        },
    }


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    _function(
        "get_case_evidence",
        "Supplied fields of the open case with E citation IDs and values, where each value sits"
        " among same-setting referred cases, and the batch's signal guide.",
        {"fields": {"type": ["array", "null"], "items": {"type": "string"}}},
    ),
    _function(
        "list_case_sources",
        "Every registered source for the open case and whether it is connected.",
        {},
    ),
    _function(
        "get_case_source",
        "Read one source for the open case. For documents, omit document_id to list uploads,"
        " or give document_id and page to read a page (D citation). Other kinds report status.",
        {
            "kind": {
                "type": "string",
                "enum": ["documents", "payments", "policy", "investigation_history"],
            },
            "document_id": {"type": ["string", "null"]},
            "page": {"type": ["integer", "null"]},
        },
    ),
    _function(
        "search_domain_knowledge",
        "Search approved public guidance with generic words (no IDs or numbers). Returns up to"
        " five passages with K citation IDs. Guidance never proves a fact about the case.",
        {"query": {"type": "string"}},
    ),
    _function(
        "get_verification_options",
        "Playbook checks that apply to this case, with the evidence behind each.",
        {},
    ),
    _function(
        "get_review_context",
        "Saved finding decisions, the case decision and notes, attributed to the investigator.",
        {},
    ),
]


@dataclass
class ToolBox:
    """Runs tool calls for one case and remembers which citations and sources each turn read."""

    pack: CasePack
    sources: list[SourceAvailability]
    documents: CaseDocumentReader | None
    knowledge: KnowledgeReader | None
    review_context: ReviewContext = no_review_context
    readable_ids: set[str] = field(default_factory=set)
    pages: dict[str, DocumentPage] = field(default_factory=dict)
    passages: dict[str, KnowledgePassage] = field(default_factory=dict)
    checked: dict[str, SourceAvailability] = field(default_factory=dict)
    calls: int = 0

    def run(self, name: str, arguments: str) -> str:
        self.calls += 1
        try:
            args = json.loads(arguments or "{}")
            result = self._dispatch(name, args)
        except (ValueError, TypeError, KeyError) as exc:
            result = {"error": f"invalid call to {name}: {type(exc).__name__}"}
        return json.dumps(result, ensure_ascii=False, default=str)

    def _dispatch(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        match name:
            case "get_case_evidence":
                return self._evidence(args.get("fields"))
            case "list_case_sources":
                for source in self.sources:
                    self.checked[source.source_id] = source
                return {"sources": [s.model_dump(mode="json") for s in self.sources]}
            case "get_case_source":
                return self._source(args["kind"], args.get("document_id"), args.get("page"))
            case "search_domain_knowledge":
                return self._search(str(args["query"]))
            case "get_verification_options":
                return {"checks": self.pack.model_input()["playbook_checks"]}
            case "get_review_context":
                return self.review_context(self.pack.case_id)
        return {"error": f"unknown tool {name}"}

    def _mark(self, kind: SourceKind) -> None:
        # Every source a tool read is shown under the reply, including what it said.
        for source in self.sources:
            if source.kind is kind:
                self.checked[source.source_id] = source

    def _evidence(self, fields: list[str] | None) -> dict[str, Any]:
        self._mark(SourceKind.REFERRALS)
        content = self.pack.model_input()
        items = [item for item in content["evidence"] if not fields or item["field"] in set(fields)]
        self.readable_ids |= {item["id"] for item in items}
        return {
            "case_id": content["case_id"],
            "care_type": content["care_type"],
            "evidence": items,
            "signal_context": content["signal_context"],
            "signal_context_note": content["signal_context_note"],
            "signal_guide": self.pack.guide.draft.model_dump(mode="json")
            if self.pack.guide
            else None,
            "data_checks": content["data_checks"],
            "peer_amount_comparison": content.get("peer_amount_comparison"),
        }

    def _source(self, kind: str, document_id: str | None, page: int | None) -> dict[str, Any]:
        if kind in _RECORD_SOURCES:
            source = next((s for s in self.sources if s.kind.value == kind), None)
            status = source or SourceAvailability(
                source_id=kind,
                kind=SourceKind(kind),
                display_name=kind.replace("_", " "),
                status=SourceStatus.UNAVAILABLE,
                reason_code=KnownReasonCode.NOT_CONNECTED,
            )
            self.checked[status.source_id] = status
            # Unconnected means unknown, never "no records": say so instead of guessing.
            return {"status": status.status.value, "reason": status.reason_code, "records": None}
        self._mark(SourceKind.DOCUMENTS)
        if self.documents is None:
            return {"status": "unavailable", "reason": KnownReasonCode.NOT_CONNECTED.value}
        case_id = self.pack.case_id
        listing = self.documents.list_documents(case_id)
        if document_id is None or listing.status is SourceStatus.ERROR:
            return listing.model_dump(mode="json")
        document = next((d for d in listing.data or [] if d.document_id == document_id), None)
        if document is None:
            return {"status": "empty", "reason": "no such document on this case"}
        if document.mentions_only_other_claim_numbers:
            return {"status": "unavailable", "reason": "claim_number_mismatch"}
        try:
            excerpt = self.documents.read_excerpt(case_id, document_id, f"p{page or 1}")
        except (DocumentNotFoundError, PageNotFoundError):
            return {"status": "empty", "reason": "no such document or page on this case"}
        if excerpt.text:
            self.readable_ids.add(excerpt.citation.citation_id)
            self.pages[excerpt.citation.citation_id] = excerpt
        return {
            "id": excerpt.citation.citation_id,
            "provenance": "investigator-supplied, not verified with a source system",
            "text_status": excerpt.text_status.value,
            "text": excerpt.text,
        }

    def _search(self, query: str) -> dict[str, Any]:
        self._mark(SourceKind.PUBLIC_GUIDANCE)
        if self.knowledge is None:
            return {"status": "unavailable", "reason": KnownReasonCode.NOT_CONNECTED.value}
        try:
            request = KnowledgeSearchRequest(
                queries=[query], care_setting=self.pack.case.baseline.care_setting
            )
        except ValidationError:
            return {"error": "use generic words only: no case IDs, claim numbers or values"}
        result = self.knowledge.search(request)
        if result.data is None:
            return {"status": result.status.value, "reason": result.reason_code}
        passages = [hit.passage for hit in result.data.passages]
        self.readable_ids |= {passage.citation_id for passage in passages}
        self.passages |= {passage.citation_id: passage for passage in passages}
        return {
            "status": "available",
            "mode": result.data.mode.value,
            "passages": [
                {
                    "id": p.citation_id,
                    "publisher": p.source.publisher,
                    "scope": p.source.scope,
                    "text": p.text,
                }
                for p in passages
            ],
        }
