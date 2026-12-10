import { ApiRequestError, errorFromResponse } from './errors'
import type {
  AssessmentDetail,
  CaseDetail,
  CaseDocumentDetail,
  CaseDocumentsRead,
  ChatThread,
  ChatTurn,
  CitationResolution,
  DocumentCategory,
  DocumentPage,
  DocumentUploadResult,
  HealthResponse,
  QueueResponse,
  ReassessResult,
  RuntimeInfo,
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
  /** One saved assessment version, exactly as validated. */
  getAssessment(caseId: string, assessmentId: string, signal?: AbortSignal): Promise<AssessmentDetail>
  /** What an E, D or K citation opens on this case. */
  resolveCitation(caseId: string, citationId: string, signal?: AbortSignal): Promise<CitationResolution>
  /** The case's saved conversation; readable without live AI. */
  getChat(caseId: string, signal?: AbortSignal): Promise<ChatThread>
  /** Ask about the assessment on screen. A failed reply saves nothing, so it can be retried. */
  sendChat(caseId: string, input: ChatInput, signal?: AbortSignal): Promise<ChatTurn>
  /** A fresh AI assessment as a new version; fails with stale_assessment if one is newer. */
  reassess(caseId: string, expectedAssessmentId: string, signal?: AbortSignal): Promise<ReassessResult>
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
        headers: { Accept: 'application/json', ...(init.headers as Record<string, string>) },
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

  const postJson = <T>(path: string, body: unknown, signal?: AbortSignal) =>
    requestJson<T>(path, {
      method: 'POST',
      body: JSON.stringify(body),
      headers: { 'Content-Type': 'application/json' },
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
    getChat: (caseId, signal) => requestJson<ChatThread>(`${casePath(caseId)}/chat`, { signal }),
    sendChat: (caseId, input, signal) =>
      postJson<ChatTurn>(
        `${casePath(caseId)}/chat`,
        {
          message: input.message,
          assessment_id: input.assessmentId,
          document_ids: input.documentIds ?? [],
        },
        signal,
      ),
    reassess: (caseId, expectedAssessmentId, signal) =>
      postJson<ReassessResult>(
        `${casePath(caseId)}/reassessments`,
        { expected_assessment_id: expectedAssessmentId },
        signal,
      ),
  }
}
