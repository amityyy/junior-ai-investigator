import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import type { ApiClient } from '../../api/client'
import { ApiRequestError } from '../../api/errors'
import type { RuntimeInfo } from '../../api/types'
import { examples } from '../../test/examples'
import { RuntimeStatus } from './RuntimeStatus'

function clientReturning(...results: Array<RuntimeInfo | Error>): ApiClient {
  const getRuntime = vi.fn()
  for (const result of results) {
    if (result instanceof Error) getRuntime.mockRejectedValueOnce(result)
    else getRuntime.mockResolvedValueOnce(result)
  }
  return {
    getRuntime,
    getHealth: vi.fn(),
    getQueue: vi.fn(),
    getCase: vi.fn(),
  }
}

describe('RuntimeStatus', () => {
  it('shows the foundation state: connected, no assessments, live AI off', async () => {
    render(<RuntimeStatus client={clientReturning(examples.runtimeNotReady)} />)

    expect(screen.getByRole('status')).toHaveTextContent('Connecting to the API')
    expect(await screen.findByRole('heading', { name: 'System status' })).toBeInTheDocument()
    expect(screen.getByText('Connected')).toBeInTheDocument()
    expect(screen.getByText('No assessments loaded')).toBeInTheDocument()
    expect(screen.getByText('Live AI off')).toBeInTheDocument()
  })

  it('labels fixture data so it cannot pass for AI output', async () => {
    render(<RuntimeStatus client={clientReturning(examples.runtimeFixture)} />)

    expect(await screen.findByText('Test fixtures — not AI output')).toBeInTheDocument()
  })

  it('shows the request ID on failure and recovers on retry', async () => {
    const failure = new ApiRequestError({
      code: 'internal_error',
      message: 'Something went wrong on the server.',
      status: 500,
      requestId: 'req_abc12345',
      retryable: false,
    })
    render(<RuntimeStatus client={clientReturning(failure, examples.runtimeNotReady)} />)

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Something went wrong on the server.')
    expect(alert).toHaveTextContent('req_abc12345')

    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))

    expect(await screen.findByRole('heading', { name: 'System status' })).toBeInTheDocument()
  })
})
