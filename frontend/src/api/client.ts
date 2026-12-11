import { ApiRequestError, errorFromResponse } from './errors'
import type {
  AssessmentDetail,
  AssessmentHistory,
  CaseDetail,
  CaseDocumentDetail,
  CaseDocumentsRead,
  CaseNote,
  CaseReview,
  DispositionRecord,
  DispositionRequest,
  FindingDecision,
  FindingDecisionRequest,
  ChatThread,
  ChatTurn,
  CitationResolution,
  DocumentCategory,
  DocumentPage,
  DocumentUploadResult,
  HealthResponse,
  LaneOverride,
  LaneOverrideRequest,
  QueueResponse,
  RecordsRequestDraft,
  RecordsRequestSave,
  ReassessResult,
  RuntimeInfo,
  SignalGuideNote,
  SignalGuideNoteRequest,
  SignalGuideRead,
} from './types'

type FetchLike = (input: string, init?: RequestInit) => Promise<Response>

export interface DocumentUpload {
  file: Blob
  /** Sent as the file name; its extension must match the file's contents. */
  fileName: string
  category?: DocumentCategory
  title?: string
}

export interface ApiClient {
  getHealth(signal?: AbortSignal): Promise<HealthResponse>
  getRuntime(signal?: AbortSignal): Promise<RuntimeInfo>
  getQueue(signal?: AbortSignal): Promise<QueueResponse>
  getCase(caseId: string, signal?: AbortSignal): Promise<CaseDetail>
  listDocuments(caseId: string, signal?: AbortSignal): Promise<CaseDocumentsRead>
  /** Resolves for both a new upload and a duplicate; check `duplicate` on the result. */
  uploadDocument(
    caseId: string,
    upload: DocumentUpload,
    signal?: AbortSignal,
  ): Promise<DocumentUploadResult>
  getDocument(caseId: string, documentId: string, signal?: AbortSignal): Promise<CaseDocumentDetail>
  getDocumentPage(
    caseId: string,
    documentId: string,
    pageNumber: number,
    signal?: AbortSignal,
  ): Promise<DocumentPage>
  /** A same-origin link that downloads the original file. */
  documentFileUrl(caseId: string, documentId: string): string
  /** Saved decisions, notes and whether closing is allowed, as the backend decides. */
  getReview(caseId: string, signal?: AbortSignal): Promise<CaseReview>
  addNote(caseId: string, text: string): Promise<CaseNote>
  /** Accept or reject one finding of the assessment on screen; rejecting needs a reason. */
  decideFinding(
    caseId: string,
    findingId: string,
    request: FindingDecisionRequest,
  ): Promise<FindingDecision>
  /** Rejects with `stale_assessment` or `review_blocked` (409) when nothing was saved. */
  decideCase(caseId: string, request: DispositionRequest): Promise<DispositionRecord>
  moveToVerifyNext(caseId: string, request: LaneOverrideRequest): Promise<LaneOverride>
  getRecordsRequest(caseId: string, signal?: AbortSignal): Promise<RecordsRequestDraft>
  saveRecordsRequest(caseId: string, request: RecordsRequestSave): Promise<RecordsRequestDraft>
  /** One saved assessment version, exactly as validated. */
  getAssessment(caseId: string, assessmentId: string, signal?: AbortSignal): Promise<AssessmentDetail>
  /** What an E, D or K citation opens on this case. */
  resolveCitation(caseId: string, citationId: string, signal?: AbortSignal): Promise<CitationResolution>
  /** Every saved version of the case's assessment, oldest first. */
  getAssessmentHistory(caseId: string, signal?: AbortSignal): Promise<AssessmentHistory>
  /** The case's saved conversation; readable without live AI. */
  getChat(caseId: string, signal?: AbortSignal): Promise<ChatThread>
  /** Ask about the assessment on screen. A failed reply saves nothing, so it can be retried. */
  sendChat(caseId: string, input: ChatInput, signal?: AbortSignal): Promise<ChatTurn>
  /** A fresh AI assessment as a new version; fails with stale_assessment if one is newer. */
  reassess(caseId: string, expectedAssessmentId: string, signal?: AbortSignal): Promise<ReassessResult>
  /** How the AI read the ten signals for the loaded batch, with every investigator note. */
  getSignalGuide(signal?: AbortSignal): Promise<SignalGuideRead>
  /** A note on the guide on screen; fails with stale_assessment if a newer guide is loaded. */
  addSignalGuideNote(request: SignalGuideNoteRequest): Promise<SignalGuideNote>
}

export interface ChatInput {
  message: string
  /** The assessment on screen; the reply explains this exact version. */
  assessmentId: string
  documentIds?: string[]
}

export interface ApiClientOptions {
  /** Same-origin `/api` by default: Vite proxies it in development, FastAPI serves it in a build. */
  baseUrl?: string
  fetch?: FetchLike
}

/** Typed access to the backend. The browser never talks to databases or the model directly. */
export function createApiClient(options: ApiClientOptions = {}): ApiClient {
  const baseUrl = options.baseUrl ?? '/api'
  // Wrap the global fetch so it is not called with the client object as `this`.
  const fetchImpl: FetchLike = options.fetch ?? ((input, init) => globalThis.fetch(input, init))

  async function requestJson<T>(path: string, init: RequestInit = {}): Promise<T> {
    let response: Response
    try {
      response = await fetchImpl(`${baseUrl}${path}`, {
        ...init,
        // Merged, so a caller's Content-Type is sent alongside Accept.
        headers: { Accept: 'application/json', ...init.headers },
      })
    } catch (error) {
      // A cancelled request is not a failure; let the caller ignore it.
      if (error instanceof DOMException && error.name === 'AbortError') throw error
      // fetch rejects only when no HTTP response arrived (server down, DNS, CORS).
      throw new ApiRequestError({
        code: 'network_error',
        message: 'Could not reach the API. Check that the backend is running.',
        status: null,
        requestId: null,
        retryable: true,
      })
    }
    if (!response.ok) throw await errorFromResponse(response)
    // Types come from the generated OpenAPI schema; the backend validates the response shape.
    try {
      return (await response.json()) as T
    } catch {
      throw new ApiRequestError({
        code: 'unexpected_response',
        message: 'The API returned a response that is not JSON.',
        status: response.status,
        requestId: response.headers.get('X-Request-ID'),
        retryable: false,
      })
    }
  }

  const sendJson = <T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> =>
    requestJson<T>(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal,
    })

  const casePath = (caseId: string) => `/cases/${encodeURIComponent(caseId)}`
  const documentPath = (caseId: string, documentId: string) =>
    `${casePath(caseId)}/documents/${encodeURIComponent(documentId)}`

  return {
    getHealth: (signal) => requestJson<HealthResponse>('/health', { signal }),
    getRuntime: (signal) => requestJson<RuntimeInfo>('/runtime', { signal }),
    getQueue: (signal) => requestJson<QueueResponse>('/queue', { signal }),
    getCase: (caseId, signal) => requestJson<CaseDetail>(casePath(caseId), { signal }),
    listDocuments: (caseId, signal) =>
      requestJson<CaseDocumentsRead>(`${casePath(caseId)}/documents`, { signal }),
    uploadDocument: (caseId, upload, signal) => {
      const form = new FormData()
      form.append('file', upload.file, upload.fileName)
      if (upload.category) form.append('category', upload.category)
      if (upload.title) form.append('title', upload.title)
      // No Content-Type header: the browser adds the multipart boundary itself.
      return requestJson<DocumentUploadResult>(`${casePath(caseId)}/documents`, {
        method: 'POST',
        body: form,
        signal,
      })
    },
    getDocument: (caseId, documentId, signal) =>
      requestJson<CaseDocumentDetail>(documentPath(caseId, documentId), { signal }),
    getDocumentPage: (caseId, documentId, pageNumber, signal) =>
      requestJson<DocumentPage>(`${documentPath(caseId, documentId)}/pages/${pageNumber}`, {
        signal,
      }),
    documentFileUrl: (caseId, documentId) => `${baseUrl}${documentPath(caseId, documentId)}/file`,
    getReview: (caseId, signal) => requestJson<CaseReview>(`${casePath(caseId)}/review`, { signal }),
    addNote: (caseId, text) => sendJson<CaseNote>(`${casePath(caseId)}/notes`, { text }),
    getSignalGuide: (signal) => requestJson<SignalGuideRead>('/signal-guide', { signal }),
    addSignalGuideNote: (request) => sendJson<SignalGuideNote>('/signal-guide/notes', request),
    decideFinding: (caseId, findingId, request) =>
      sendJson<FindingDecision>(
        `${casePath(caseId)}/findings/${encodeURIComponent(findingId)}/decision`,
        request,
      ),
    decideCase: (caseId, request) =>
      sendJson<DispositionRecord>(`${casePath(caseId)}/disposition`, request),
    moveToVerifyNext: (caseId, request) =>
      sendJson<LaneOverride>(`${casePath(caseId)}/lane-override`, request),
    getRecordsRequest: (caseId, signal) =>
      requestJson<RecordsRequestDraft>(`${casePath(caseId)}/records-request`, { signal }),
    saveRecordsRequest: (caseId, request) =>
      sendJson<RecordsRequestDraft>(`${casePath(caseId)}/records-request`, request),
    getAssessment: (caseId, assessmentId, signal) =>
      requestJson<AssessmentDetail>(
        `${casePath(caseId)}/assessments/${encodeURIComponent(assessmentId)}`,
        { signal },
      ),
    resolveCitation: (caseId, citationId, signal) =>
      requestJson<CitationResolution>(
        `${casePath(caseId)}/citations/${encodeURIComponent(citationId)}`,
        { signal },
      ),
    getAssessmentHistory: (caseId, signal) =>
      requestJson<AssessmentHistory>(`${casePath(caseId)}/assessment-versions`, { signal }),
    getChat: (caseId, signal) => requestJson<ChatThread>(`${casePath(caseId)}/chat`, { signal }),
    sendChat: (caseId, input, signal) =>
      sendJson<ChatTurn>(
        `${casePath(caseId)}/chat`,
        {
          message: input.message,
          assessment_id: input.assessmentId,
          document_ids: input.documentIds ?? [],
        },
        signal,
      ),
    reassess: (caseId, expectedAssessmentId, signal) =>
      sendJson<ReassessResult>(
        `${casePath(caseId)}/reassessments`,
        { expected_assessment_id: expectedAssessmentId },
        signal,
      ),
  }
}
