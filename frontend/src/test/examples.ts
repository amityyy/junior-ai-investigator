// Contract examples shared with the backend tests. `.fixture` files are test data, not AI output.
import caseDetailFixture from '../../../contracts/examples/case-detail.fixture.json'
import staleAssessmentError from '../../../contracts/examples/error.stale-assessment.json'
import queueFixture from '../../../contracts/examples/queue.fixture.json'
import runtimeFixture from '../../../contracts/examples/runtime.fixture.json'
import runtimeNotReady from '../../../contracts/examples/runtime.not-ready.json'
import type {
  CaseDetail,
  ErrorEnvelope,
  QueueResponse,
  RuntimeInfo,
} from '../api/types'

export const examples = {
  caseDetailFixture: caseDetailFixture as CaseDetail,
  queueFixture: queueFixture as QueueResponse,
  runtimeFixture: runtimeFixture as RuntimeInfo,
  runtimeNotReady: runtimeNotReady as RuntimeInfo,
  staleAssessmentError: staleAssessmentError as ErrorEnvelope,
}

export function jsonResponse(body: unknown, init: ResponseInit = {}): Response {
  return new Response(JSON.stringify(body), {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init.headers },
  })
}
