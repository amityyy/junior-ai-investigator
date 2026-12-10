import { describe, expect, it, vi } from 'vitest'

import { examples, jsonResponse } from '../test/examples'
import { createApiClient } from './client'
import { ApiRequestError } from './errors'

describe('createApiClient', () => {
  it('reads JSON from the same-origin /api prefix', async () => {
    const fetch = vi.fn().mockResolvedValue(jsonResponse(examples.runtimeNotReady))
    const client = createApiClient({ fetch })

    const runtime = await client.getRuntime()

    expect(runtime).toEqual(examples.runtimeNotReady)
    expect(fetch).toHaveBeenCalledWith('/api/runtime', expect.objectContaining({
      headers: { Accept: 'application/json' },
    }))
  })

  it('encodes case IDs in the path', async () => {
    const fetch = vi.fn().mockResolvedValue(jsonResponse(examples.caseDetailFixture))

    await createApiClient({ fetch }).getCase('C 9002/x')

    expect(fetch).toHaveBeenCalledWith('/api/cases/C%209002%2Fx', expect.anything())
  })

  it('turns an error envelope into a typed error with its request ID', async () => {
    const fetch = vi
      .fn()
      .mockResolvedValue(jsonResponse(examples.staleAssessmentError, { status: 409 }))

    const error = await createApiClient({ fetch }).getQueue().catch((caught: unknown) => caught)

    expect(error).toBeInstanceOf(ApiRequestError)
    expect(error).toMatchObject({
      code: 'stale_assessment',
      status: 409,
      requestId: examples.staleAssessmentError.error.request_id,
      retryable: false,
      details: examples.staleAssessmentError.error.details,
    })
  })

  it('reports a non-JSON error as unexpected, keeping the request ID header', async () => {
    const fetch = vi.fn().mockResolvedValue(
      new Response('Bad gateway', { status: 502, headers: { 'X-Request-ID': 'req_proxy0001' } }),
    )

    const error = await createApiClient({ fetch }).getHealth().catch((caught: unknown) => caught)

    expect(error).toMatchObject({
      code: 'unexpected_response',
      status: 502,
      requestId: 'req_proxy0001',
      retryable: true,
    })
  })

  it('reports an unreachable backend as a retryable network error', async () => {
    const fetch = vi.fn().mockRejectedValue(new TypeError('Failed to fetch'))

    const error = await createApiClient({ fetch }).getRuntime().catch((caught: unknown) => caught)

    expect(error).toMatchObject({ code: 'network_error', status: null, retryable: true })
  })

  it('lets an aborted request stay an abort', async () => {
    const abort = new DOMException('aborted', 'AbortError')
    const fetch = vi.fn().mockRejectedValue(abort)

    await expect(createApiClient({ fetch }).getRuntime()).rejects.toBe(abort)
  })
})
