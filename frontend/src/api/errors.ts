import type { ErrorEnvelope, FieldIssue, ServerErrorCode } from './types'

/** Errors raised in the browser, before or instead of a server error envelope. */
export type ClientErrorCode = 'network_error' | 'unexpected_response'
export type ApiErrorCode = ServerErrorCode | ClientErrorCode

export const REQUEST_ID_HEADER = 'X-Request-ID'

interface ApiRequestErrorInit {
  code: ApiErrorCode
  message: string
  status: number | null
  requestId: string | null
  retryable: boolean
  fieldIssues?: readonly FieldIssue[]
  details?: Readonly<Record<string, string>>
}

/** A failed API call, carrying the request ID so the user can report it. */
export class ApiRequestError extends Error {
  readonly code: ApiErrorCode
  readonly status: number | null
  readonly requestId: string | null
  readonly retryable: boolean
  readonly fieldIssues: readonly FieldIssue[]
  readonly details: Readonly<Record<string, string>>

  constructor(init: ApiRequestErrorInit) {
    super(init.message)
    this.name = 'ApiRequestError'
    this.code = init.code
    this.status = init.status
    this.requestId = init.requestId
    this.retryable = init.retryable
    this.fieldIssues = init.fieldIssues ?? []
    this.details = init.details ?? {}
  }
}

// Runtime guard: a proxy or crashed server can return a body that is not our envelope.
export function isErrorEnvelope(value: unknown): value is ErrorEnvelope {
  if (typeof value !== 'object' || value === null || !('error' in value)) return false
  const error: unknown = value.error
  return (
    typeof error === 'object' &&
    error !== null &&
    'code' in error &&
    typeof error.code === 'string' &&
    'message' in error &&
    typeof error.message === 'string' &&
    'request_id' in error &&
    typeof error.request_id === 'string' &&
    'retryable' in error &&
    typeof error.retryable === 'boolean'
  )
}

export async function errorFromResponse(response: Response): Promise<ApiRequestError> {
  const headerRequestId = response.headers.get(REQUEST_ID_HEADER)
  let body: unknown = null
  try {
    body = await response.json()
  } catch {
    // Not JSON: handled below as an unexpected response.
  }
  if (isErrorEnvelope(body)) {
    const { error } = body
    return new ApiRequestError({
      code: error.code,
      message: error.message,
      status: response.status,
      requestId: error.request_id,
      retryable: error.retryable,
      fieldIssues: error.field_issues,
      details: error.details,
    })
  }
  return new ApiRequestError({
    code: 'unexpected_response',
    message: `The API returned an unexpected response (HTTP ${response.status}).`,
    status: response.status,
    requestId: headerRequestId,
    retryable: response.status >= 500,
  })
}
