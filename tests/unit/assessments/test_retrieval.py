from __future__ import annotations

from investigator.assessments.retrieval import SIGNAL_QUERIES, search_request
from investigator.referrals import ReferralField
from investigator.rules import BaselineReport


def test_a_case_with_every_signal_set_builds_one_bounded_request(report: BaselineReport) -> None:
    # C9010 has all four flags and elevated numbers; too many topics once broke the request.
    request = search_request(report.get("C9010"))

    duplicate = SIGNAL_QUERIES[ReferralField.DUPLICATE_SERVICE_BILLED]
    visits = SIGNAL_QUERIES[ReferralField.WEEKLY_VISIT_FREQUENCY]
    assert request.queries[:3] == [duplicate.concern, duplicate.alternative, visits.concern]
    assert len(request.queries) == 4
    assert len(request.topics) == 4
