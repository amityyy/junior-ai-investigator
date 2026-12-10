// Contract examples shared with the backend tests. `.fixture` files are test data, not AI output.
import assessmentDetailFixture from '../../../contracts/examples/assessment-detail.fixture.json'
import caseDetailFixture from '../../../contracts/examples/case-detail.fixture.json'
import caseReview from '../../../contracts/examples/case-review.awaiting-evidence.json'
import quickClose from '../../../contracts/examples/disposition.quick-close.json'
import citationPassage from '../../../contracts/examples/citation.public-passage.json'
import documentDetail from '../../../contracts/examples/document-detail.partial-text.json'
import documentPage from '../../../contracts/examples/document-page.extracted.json'
import documentUpload from '../../../contracts/examples/document-upload.created.json'
import documentsNotSupplied from '../../../contracts/examples/documents.not-supplied.json'
import findingRejected from '../../../contracts/examples/finding-decision.rejected.json'
import reviewBlockedError from '../../../contracts/examples/error.review-blocked.json'
import staleAssessmentError from '../../../contracts/examples/error.stale-assessment.json'
import queueFixture from '../../../contracts/examples/queue.fixture.json'
import recordsRequestTemplate from '../../../contracts/examples/records-request.template.json'
import runtimeFixture from '../../../contracts/examples/runtime.fixture.json'
import runtimeNotReady from '../../../contracts/examples/runtime.not-ready.json'
import type {
  AssessmentDetail,
  CaseDetail,
  CaseReview,
  DispositionRecord,
  FindingDecision,
  RecordsRequestDraft,
  CaseDocumentDetail,
  CaseDocumentsRead,
  CitationResolution,
  DocumentPage,
  DocumentUploadResult,
  ErrorEnvelope,
  QueueResponse,
  RuntimeInfo,
} from '../api/types'

export const examples = {
  assessmentDetailFixture: assessmentDetailFixture as AssessmentDetail,
  caseDetailFixture: caseDetailFixture as CaseDetail,
  caseReview: caseReview as CaseReview,
  citationPassage: citationPassage as CitationResolution,
  documentDetail: documentDetail as CaseDocumentDetail,
  documentPage: documentPage as DocumentPage,
  documentUpload: documentUpload as DocumentUploadResult,
  documentsNotSupplied: documentsNotSupplied as CaseDocumentsRead,
  findingRejected: findingRejected as FindingDecision,
  quickClose: quickClose as DispositionRecord,
  queueFixture: queueFixture as QueueResponse,
  recordsRequestTemplate: recordsRequestTemplate as RecordsRequestDraft,
  reviewBlockedError: reviewBlockedError as ErrorEnvelope,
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
