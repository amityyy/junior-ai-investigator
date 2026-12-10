import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { ApiClient } from '../../api/client'
import { ApiRequestError } from '../../api/errors'
import type { CaseReview } from '../../api/types'
import { stubApiClient } from '../../test/apiClient'
import { examples } from '../../test/examples'
import { WorkspaceApp } from './WorkspaceApp'

const C9002_V1 = 'asm_C9002_v1_b2b2b2b2b2b2'

function go(hash: string) {
  window.location.hash = hash
}

function caseClient(overrides: Partial<ApiClient> = {}): ApiClient {
  return stubApiClient({
    getCase: vi.fn().mockResolvedValue(examples.caseDetailFixture),
    getReview: vi.fn().mockResolvedValue(examples.caseReview),
    listDocuments: vi.fn().mockResolvedValue(examples.documentsNotSupplied),
    getRecordsRequest: vi.fn().mockResolvedValue(examples.recordsRequestTemplate),
    ...overrides,
  })
}

afterEach(() => go(''))

describe('WorkspaceApp', () => {
  it('opens on the morning briefing with counts that link to the queue', async () => {
    go('#/')
    render(<WorkspaceApp client={stubApiClient({ getQueue: vi.fn().mockResolvedValue(examples.queueFixture) })} />)

    const briefing = await screen.findByRole('region', { name: 'Morning briefing' })
    expect(within(briefing).getByText(/Test fixtures — not AI output/)).toBeInTheDocument()
    expect(within(briefing).getByRole('link', { name: /where the AI and the rules disagree/ })).toHaveAttribute(
      'href',
      '#/queue?filter=disagreements',
    )
    const problems = within(briefing).getAllByText(/Data to check/)
    expect(problems.map((item) => item.textContent)).toContainEqual(
      expect.stringContaining('C9002, C9003'),
    )
  })

  it('explains that no batch is loaded instead of showing an empty queue', async () => {
    go('#/queue')
    const notReady = new ApiRequestError({
      code: 'assessments_not_ready',
      message: 'No assessment batch is loaded. Prepare or load the assessments, then reload.',
      status: 503,
      requestId: 'req_notready01',
      retryable: false,
    })
    render(<WorkspaceApp client={stubApiClient({ getQueue: vi.fn().mockRejectedValue(notReady) })} />)

    expect(await screen.findByRole('alert')).toHaveTextContent('No assessments loaded yet')
  })

  it('filters the queue to AI vs. rules cases and shows holds and status', async () => {
    go('#/queue?filter=disagreements')
    render(<WorkspaceApp client={stubApiClient({ getQueue: vi.fn().mockResolvedValue(examples.queueFixture) })} />)

    const table = await screen.findByRole('table')
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(1)
    expect(rows[0]).toHaveTextContent('C9002')
    expect(rows[0]).toHaveTextContent('AI vs. rules: rules say Uncertain')
    expect(rows[0]).toHaveTextContent('Hold: Shared claim number')
    expect(rows[0]).toHaveTextContent('Awaiting evidence')
  })
})

describe('CaseView', () => {
  it('shows the call, holds and a missing value as missing, never as zero', async () => {
    go('#/cases/C9002')
    render(<WorkspaceApp client={caseClient()} />)

    expect(await screen.findByRole('heading', { name: /C9002/, level: 2 })).toBeInTheDocument()
    expect(screen.getByText('Needs verification')).toBeInTheDocument()
    expect(screen.getByRole('note')).toHaveTextContent('Shared claim number')
    const evidence = screen.getByRole('region', { name: 'Case evidence' })
    expect(within(evidence).getByRole('row', { name: /Billing compared with peers/ })).toHaveTextContent(
      'Missing — needs checking',
    )
    expect(evidence).toHaveTextContent('Payment records: Not connected')
    expect(evidence).toHaveTextContent('Investigator uploads: Not supplied by any connected source')
  })

  it('opens a citation beside the case and labels public guidance as not evidence', async () => {
    go('#/cases/C9002')
    render(<WorkspaceApp client={caseClient()} />)

    fireEvent.click(await screen.findByRole('button', { name: 'Duplicate service billed: yes' }))
    expect(screen.getByRole('complementary', { name: /E:C9002:duplicate_service_billed/ })).toHaveTextContent(
      'Case evidence, as supplied by the referral file.',
    )

    fireEvent.click(screen.getByRole('button', { name: 'CMS: Duplicate claims, description' }))
    expect(screen.getByRole('complementary', { name: /K:/ })).toHaveTextContent(
      'never proves a fact about this case',
    )
  })

  it('blocks closing a held case on screen and lists why', async () => {
    go('#/cases/C9002')
    render(<WorkspaceApp client={caseClient()} />)

    const close = await screen.findByRole('radio', { name: 'No further SIU work' })
    expect(close).toBeDisabled()
    expect(screen.getByText(/No further SIU work is blocked/).closest('.notice')).toHaveTextContent(
      'Shared claim number',
    )
  })

  it('saves a decision against the assessment on screen and reloads the review', async () => {
    go('#/cases/C9002')
    const decideCase = vi.fn().mockResolvedValue({
      ...examples.caseReview.dispositions[0],
      status: 'escalated_for_review',
    })
    const getReview = vi.fn().mockResolvedValue(examples.caseReview)
    render(<WorkspaceApp client={caseClient({ decideCase, getReview })} />)

    fireEvent.click(await screen.findByRole('radio', { name: 'Escalated for review' }))
    fireEvent.change(screen.getByLabelText('Reason'), { target: { value: 'Signals agree.' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save decision' }))

    await waitFor(() => expect(getReview).toHaveBeenCalledTimes(2))
    expect(decideCase).toHaveBeenCalledWith('C9002', {
      expected_assessment_id: C9002_V1,
      status: 'escalated_for_review',
      reason: 'Signals agree.',
      source: 'case_detail',
      confirmed: false,
    })
  })

  it('says nothing was saved when the assessment changed and offers a refresh', async () => {
    go('#/cases/C9002')
    const stale = new ApiRequestError({
      code: 'stale_assessment',
      message: 'The case changed since you opened it. Refresh and try again.',
      status: 409,
      requestId: 'req_stale0001',
      retryable: false,
      details: examples.staleAssessmentError.error.details,
    })
    render(<WorkspaceApp client={caseClient({ decideCase: vi.fn().mockRejectedValue(stale) })} />)

    fireEvent.click(await screen.findByRole('radio', { name: 'Awaiting evidence' }))
    fireEvent.change(screen.getByLabelText('Reason'), { target: { value: 'Still waiting.' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save decision' }))

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Nothing was saved.')
    expect(within(alert).getByRole('button', { name: 'Refresh the case' })).toBeInTheDocument()
  })

  it('shows saved notes as the investigator report and the decision history', async () => {
    go('#/cases/C9002')
    render(<WorkspaceApp client={caseClient()} />)

    const review = await screen.findByRole('region', { name: 'Review' })
    expect(review).toHaveTextContent("Investigator's report")
    expect(review).toHaveTextContent(examples.caseReview.notes[0]!.text)
    expect(review).toHaveTextContent(`based on ${C9002_V1}`)
  })

  it('edits the records-request template and saves it as a version', async () => {
    go('#/cases/C9002')
    const saveRecordsRequest = vi.fn().mockResolvedValue({
      ...examples.recordsRequestTemplate,
      origin: 'edited',
      version: 1,
      saved_by: 'Local investigator',
      saved_at: '2026-01-16T09:00:00Z',
    })
    render(<WorkspaceApp client={caseClient({ saveRecordsRequest })} />)

    const editor = await screen.findByLabelText('Records request (Markdown)')
    expect((editor as HTMLTextAreaElement).value).toContain('Payment and reversal history')
    fireEvent.change(editor, { target: { value: 'Edited request.' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save version' }))

    await waitFor(() =>
      expect(saveRecordsRequest).toHaveBeenCalledWith('C9002', {
        expected_assessment_id: C9002_V1,
        body_markdown: 'Edited request.',
      }),
    )
  })

  it('mounts the conversation panel slot with the assessment on screen', async () => {
    go('#/cases/C9002')
    const slot = vi.fn(({ assessmentId }: { assessmentId: string }) => (
      <section aria-label="Ask this case">Asking about {assessmentId}</section>
    ))
    render(<WorkspaceApp client={caseClient()} conversationSlot={slot} />)

    expect(await screen.findByRole('region', { name: 'Ask this case' })).toHaveTextContent(
      `Asking about ${C9002_V1}`,
    )
  })
})

describe('QuickReview', () => {
  const eligible: CaseReview = {
    case_id: 'C9004',
    review_status: 'not_started',
    current_assessment_id: 'asm_C9004_v2_d4d4d4d4d4d4',
    closure: { allowed: true, blocking_holds: [] },
    quick_review_eligible: true,
    lane_override: null,
    dispositions: [],
    notes: [],
  }
  const queue = {
    ...examples.queueFixture,
    items: examples.queueFixture.items.map((item) =>
      item.case_id === 'C9004' ? { ...item, review_status: 'not_started' as const } : item,
    ),
  }

  it('shows one eligible case and closes it with a quick-review decision', async () => {
    go('#/quick-review')
    const decideCase = vi.fn().mockResolvedValue({ ...examples.quickClose, second_look: true })
    render(
      <WorkspaceApp
        client={stubApiClient({
          getQueue: vi.fn().mockResolvedValue(queue),
          getReview: vi.fn().mockResolvedValue(eligible),
          decideCase,
        })}
      />,
    )

    expect(await screen.findByRole('heading', { name: /C9004/ })).toBeInTheDocument()
    expect(screen.queryByText('C9002')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Confirm: no further SIU work' }))

    expect(await screen.findByRole('status')).toHaveTextContent("marked for a supervisor's second look")
    expect(decideCase).toHaveBeenCalledWith(
      'C9004',
      expect.objectContaining({ source: 'quick_review', confirmed: true, status: 'no_further_siu_work' }),
    )
    expect(screen.getByText('No cases are waiting in Quick review.')).toBeInTheDocument()
  })

  it('moves a case to Verify next only with a reason', async () => {
    go('#/quick-review')
    const moveToVerifyNext = vi.fn().mockResolvedValue({})
    render(
      <WorkspaceApp
        client={stubApiClient({
          getQueue: vi.fn().mockResolvedValue(queue),
          getReview: vi.fn().mockResolvedValue(eligible),
          moveToVerifyNext,
        })}
      />,
    )

    fireEvent.click(await screen.findByRole('button', { name: 'Move to Verify next' }))
    const move = screen.getByRole('button', { name: 'Move it' })
    expect(move).toBeDisabled()
    fireEvent.change(screen.getByLabelText('Why does it need a closer look?'), {
      target: { value: 'Billing looks unusual.' },
    })
    fireEvent.click(move)

    await waitFor(() =>
      expect(moveToVerifyNext).toHaveBeenCalledWith('C9004', {
        expected_assessment_id: 'asm_C9004_v2_d4d4d4d4d4d4',
        reason: 'Billing looks unusual.',
      }),
    )
  })
})
