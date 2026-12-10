import { ApiRequestError, errorFromResponse } from './errors'
import type { CaseDetail, HealthResponse, QueueResponse, RuntimeInfo } from './types'

type FetchLike = (input: string, init?: RequestInit) => Promise<Response>

export interface ApiClient {
  getHealth(signal?: AbortSignal): Promise<HealthResponse>
  getRuntime(signal?: AbortSignal): Promise<RuntimeInfo>
  getQueue(signal?: AbortSignal): Promise<QueueResponse>
  getCase(caseId: string, signal?: AbortSignal): Promise<CaseDetail>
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

  async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
    let response: Response
    try {
      response = await fetchImpl(`${baseUrl}${path}`, {
        headers: { Accept: 'application/json' },
        signal,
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

  return {
    getHealth: (signal) => getJson<HealthResponse>('/health', signal),
    getRuntime: (signal) => getJson<RuntimeInfo>('/runtime', signal),
    getQueue: (signal) => getJson<QueueResponse>('/queue', signal),
    getCase: (caseId, signal) =>
      getJson<CaseDetail>(`/cases/${encodeURIComponent(caseId)}`, signal),
  }
}
