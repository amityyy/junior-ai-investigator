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

  it('posts review decisions as JSON naming the assessment on screen', async () => {
    const fetch = vi.fn().mockResolvedValue(jsonResponse(examples.quickClose, { status: 201 }))
    const request = {
      expected_assessment_id: 'asm_C9004_v2_d4d4d4d4d4d4',
      status: 'no_further_siu_work' as const,
      reason: 'FIXTURE: No strong pattern in the supplied signals.',
      source: 'quick_review' as const,
      confirmed: true,
    }

    const record = await createApiClient({ fetch }).decideCase('C9004', request)

    expect(record).toEqual(examples.quickClose)
    expect(fetch).toHaveBeenCalledWith('/api/cases/C9004/disposition', {
      method: 'POST',
      body: JSON.stringify(request),
      headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
    })
  })

  it('posts a finding verdict to the finding on the case', async () => {
    const fetch = vi.fn().mockResolvedValue(jsonResponse(examples.findingRejected, { status: 201 }))
    const request = {
      expected_assessment_id: 'asm_C9002_v1_b2b2b2b2b2b2',
      verdict: 'rejected' as const,
      reason: 'Visits match the plan.',
    }

    const decision = await createApiClient({ fetch }).decideFinding('C9002', 'f1', request)

    expect(decision).toEqual(examples.findingRejected)
    expect(fetch.mock.calls[0]?.[0]).toBe('/api/cases/C9002/findings/f1/decision')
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

describe('case documents', () => {
  it('uploads a file as multipart form data to the case', async () => {
    const fetch = vi.fn().mockResolvedValue(jsonResponse(examples.documentUpload, { status: 201 }))
    const file = new Blob(['%PDF-1.7'], { type: 'application/pdf' })

    const result = await createApiClient({ fetch }).uploadDocument('C9002', {
      file,
      fileName: 'corrected-invoice.pdf',
      category: 'invoice',
      title: 'Corrected invoice',
    })

    expect(result.document.document_id).toBe('doc-1')
    const [url, init] = fetch.mock.calls[0] as [string, RequestInit]
    expect(url).toBe('/api/cases/C9002/documents')
    expect(init.method).toBe('POST')
    expect(init.headers).toEqual({ Accept: 'application/json' })
    const form = init.body as FormData
    expect((form.get('file') as File).name).toBe('corrected-invoice.pdf')
    expect(form.get('category')).toBe('invoice')
    expect(form.get('title')).toBe('Corrected invoice')
  })

  it('reads the list, a document and a cited page from case-scoped paths', async () => {
    const fetch = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(examples.documentsNotSupplied))
      .mockResolvedValueOnce(jsonResponse(examples.documentDetail))
      .mockResolvedValueOnce(jsonResponse(examples.documentPage))
    const client = createApiClient({ fetch })

    const listing = await client.listDocuments('C9002')
    const detail = await client.getDocument('C9002', 'doc-1')
    const page = await client.getDocumentPage('C9002', 'doc-1', 1)

    expect(listing).toMatchObject({ status: 'unavailable', reason_code: 'not_supplied' })
    expect(detail.pages.map((item) => item.citation.citation_id)).toEqual([
      'D:C9002:doc-1:p1',
      'D:C9002:doc-1:p2',
    ])
    expect(page.citation.citation_id).toBe('D:C9002:doc-1:p1')
    expect(fetch.mock.calls.map(([url]) => url)).toEqual([
      '/api/cases/C9002/documents',
      '/api/cases/C9002/documents/doc-1',
      '/api/cases/C9002/documents/doc-1/pages/1',
    ])
  })

  it('builds an encoded download link for the original file', () => {
    const client = createApiClient({ baseUrl: '/api' })

    expect(client.documentFileUrl('C 9002', 'doc-1')).toBe('/api/cases/C%209002/documents/doc-1/file')
  })
})

describe('assessments and citations', () => {
  it('reads a saved assessment and resolves a citation from case-scoped paths', async () => {
    const fetch = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(examples.assessmentDetailFixture))
      .mockResolvedValueOnce(jsonResponse(examples.citationPassage))
    const client = createApiClient({ fetch })
    const { assessment_id: assessmentId } = examples.assessmentDetailFixture.assessment.summary.ref

    const detail = await client.getAssessment('C9002', assessmentId)
    const citation = await client.resolveCitation('C9002', 'K:cms-rac-0091-description')

    expect(detail.batch.provenance).toBe('fixture')
    expect(citation.passage?.passage_id).toBe('cms-rac-0091-description')
    // Citation IDs contain colons, so they are encoded as one path segment.
    expect(fetch.mock.calls.map(([url]) => url)).toEqual([
      `/api/cases/C9002/assessments/${assessmentId}`,
      '/api/cases/C9002/citations/K%3Acms-rac-0091-description',
    ])
  })
})
