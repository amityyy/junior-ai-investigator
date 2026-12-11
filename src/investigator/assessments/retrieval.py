"""Retrieve public guidance before the model judges a case. Queries are generic words built from
which signals stand out, so no case ID, claim number or value ever leaves the app."""

from __future__ import annotations

from dataclasses import dataclass

from investigator.assessments.signal_context import BatchSignals
from investigator.contracts.assessment_detail import GuidanceRetrieval
from investigator.contracts.common import KnownReasonCode, SourceStatus
from investigator.contracts.knowledge import (
    KnowledgeSearchRequest,
    KnowledgeTopic,
)
from investigator.knowledge.reader import KnowledgeReader
from investigator.referrals.schema import ReferralField
from investigator.rules.cutoffs import BILLING_INTEGRITY_FLAGS
from investigator.rules.report import CaseBaseline

MAX_QUERIES = 4
MAX_SIGNALS = 3

_F = ReferralField
_T = KnowledgeTopic


@dataclass(frozen=True, slots=True)
class SignalQueries:
    topic: KnowledgeTopic
    concern: str
    alternative: str


# Each notable signal asks about a concern and a legitimate alternative, so retrieval does not
# lean towards either explanation before the model weighs them (design plan, hybrid retrieval).
SIGNAL_QUERIES: dict[ReferralField, SignalQueries] = {
    _F.DUPLICATE_SERVICE_BILLED: SignalQueries(
        _T.DUPLICATE_BILLING,
        "duplicate claim same service billed twice compare service lines payments",
        "corrected claim void reversal resubmission",
    ),
    _F.SERVICE_OVERLAP_OTHER_PROVIDER: SignalQueries(
        _T.SERVICE_OVERLAP,
        "overlapping services another provider same dates",
        "concurrent care two providers legitimate coordination",
    ),
    _F.WEEKLY_VISIT_FREQUENCY: SignalQueries(
        _T.VISIT_FREQUENCY,
        "visit frequency services billed not provided attendance records",
        "care plan authorized visits hours of care",
    ),
    _F.WEEKEND_BILLING_RATIO: SignalQueries(
        _T.WEEKEND_BILLING,
        "weekend billing adult day services attendance",
        "residential round the clock care weekend services",
    ),
    _F.MEMBER_PROVIDER_DISTANCE_MILES: SignalQueries(
        _T.PROVIDER_DISTANCE,
        "provider distance from member services not rendered",
        "agency office billing address location",
    ),
    _F.AMOUNT_VS_PEER_AVG_PCT: SignalQueries(
        _T.PEER_AMOUNT,
        "billing above peer average inflated units upcoding",
        "rate agreement flat rate service mix",
    ),
    _F.ROUND_DOLLAR_BILLING_RATIO: SignalQueries(
        _T.ROUND_DOLLAR_BILLING,
        "round dollar billing estimated amounts",
        "flat monthly rate contract billing",
    ),
    _F.SHARED_CONTACT_WITH_PROVIDER: SignalQueries(
        _T.SHARED_CONTACT,
        "shared contact information provider family caregiver",
        "agency office shared phone contact",
    ),
}

# Quiet cases still look up how to close a review well, so a Low call can cite guidance.
_QUIET = SignalQueries(
    _T.GENERAL_INVESTIGATION,
    "claim review documentation verify services provided",
    "legitimate explanation closing review",
)


def notable_signals(case: CaseBaseline, signals: BatchSignals) -> list[ReferralField]:
    """What to look up, strongest first: the first set integrity flag, the numbers that sit
    highest among same-setting cases, a second integrity flag, then the shared-contact flag.
    This only chooses guidance to retrieve; the AI judges what any value means."""
    ranked: list[tuple[int, float, int, ReferralField]] = []
    integrity_seen = False
    for order, name in enumerate(SIGNAL_QUERIES):
        if name in BILLING_INTEGRITY_FLAGS and case.referral.flag(name) is True:
            ranked.append((2 if integrity_seen else 0, 0.0, order, name))
            integrity_seen = True
            continue
        if case.referral.flag(name) is True:
            ranked.append((3, 0.0, order, name))
            continue
        context = signals.context(case.referral, name)
        if context is None or context.kind != "number" or context.compared_cases < 2:
            continue
        # Share of other same-setting cases with a lower value: 1.0 is the highest in the setting.
        share = (context.cases_lower or 0) / (context.compared_cases - 1)
        if share >= _HIGH_SHARE:
            ranked.append((1, -share, order, name))
    return [name for *_, name in sorted(ranked)]


# A number is worth a lookup when at least three quarters of same-setting cases sit below it.
_HIGH_SHARE = 0.75


def search_request(case: CaseBaseline, signals: BatchSignals) -> KnowledgeSearchRequest:
    pairs = [SIGNAL_QUERIES[name] for name in notable_signals(case, signals)][:MAX_SIGNALS] or [
        _QUIET
    ]
    # The strongest signal asks about a concern and a legitimate alternative; the next two
    # add their concern, which keeps the request within four generic queries.
    queries = [pairs[0].concern, pairs[0].alternative, *(pair.concern for pair in pairs[1:])]
    return KnowledgeSearchRequest(
        queries=queries[:MAX_QUERIES],
        # General guidance always applies, so it is never filtered out.
        topics=sorted({pair.topic for pair in pairs} | {_T.GENERAL_INVESTIGATION}),
        care_setting=case.baseline.care_setting,
    )


def retrieve_guidance(
    case: CaseBaseline, reader: KnowledgeReader | None, signals: BatchSignals
) -> GuidanceRetrieval:
    request = search_request(case, signals)
    if reader is None:
        return GuidanceRetrieval(
            status=SourceStatus.UNAVAILABLE,
            reason_code=KnownReasonCode.NOT_CONNECTED,
            queries=request.queries,
        )
    result = reader.search(request)
    if result.data is None:
        return GuidanceRetrieval(
            status=result.status, reason_code=result.reason_code, queries=request.queries
        )
    return GuidanceRetrieval(
        status=SourceStatus.AVAILABLE,
        reason_code=result.data.degraded_reason,
        mode=result.data.mode,
        queries=request.queries,
        passages=[hit.passage for hit in result.data.passages],
        bundle_version=result.data.bundle_version,
    )
