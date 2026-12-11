import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { ApiClient } from '../../api/client'
import { ApiRequestError } from '../../api/errors'
import type {
  AssessmentDetail,
  AssessmentSummary,
  CaseReview,
  CitationResolution,
  EvidenceItem,
} from '../../api/types'
import { stubApiClient } from '../../test/apiClient'
import { examples } from '../../test/examples'
import { WorkspaceApp } from './WorkspaceApp'

const C9002_V1 = 'asm_C9002_v1_b2b2b2b2b2b2'

function go(hash: string) {
  window.location.hash = hash
}

/** PR #5's assessment fixture, re-labeled as the assessment a case or queue row shows. */
function assessmentFor(summary: AssessmentSummary): AssessmentDetail {
  const json = JSON.stringify(examples.assessmentDetailFixture).replaceAll('C9002', summary.ref.case_id)
  const detail = JSON.parse(json) as AssessmentDetail
  return { ...detail, assessment: { ...detail.assessment, summary } }
}

async function resolveCitation(_caseId: string, citationId: string): Promise<CitationResolution> {
  if (citationId.startsWith('K:')) return examples.citationPassage
  const evidence = examples.caseDetailFixture.evidence.find(
    (item) => item.citation.citation_id === citationId,
  )
  if (!evidence) throw new Error(`no fixture for ${citationId}`)
  return { citation: evidence.citation, evidence, document_page: null, passage: null }
}

function caseClient(overrides: Partial<ApiClient> = {}): ApiClient {
  return stubApiClient({
    getCase: vi.fn().mockResolvedValue(examples.caseDetailFixture),
    getAssessment: vi
      .fn()
      .mockResolvedValue(assessmentFor(examples.caseDetailFixture.current_assessment)),
    resolveCitation: vi.fn(resolveCitation),
    getReview: vi.fn().mockResolvedValue(examples.caseReview),
    listDocuments: vi.fn().mockResolvedValue(examples.documentsNotSupplied),
    getRecordsRequest: vi.fn().mockResolvedValue(examples.recordsRequestTemplate),
    getQueue: vi.fn().mockResolvedValue(examples.queueFixture),
    getAssessmentHistory: vi.fn().mockResolvedValue({
      case_id: 'C9002',
      versions: [examples.caseDetailFixture.current_assessment],
    }),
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
    expect(within(briefing).getByRole('link', { name: /to read before trusting the call/ })).toHaveAttribute(
      'href',
      '#/queue?filter=judgment',
    )
    expect(within(briefing).getByRole('link', { name: 'signal guide' })).toHaveAttribute(
      'href',
      '#/signal-guide',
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

  it('filters the queue to calls to read first and shows holds, status and how the AI used signals', async () => {
    go('#/queue?filter=judgment')
    render(<WorkspaceApp client={stubApiClient({ getQueue: vi.fn().mockResolvedValue(examples.queueFixture) })} />)

    const table = await screen.findByRole('table')
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(1)
    expect(rows[0]).toHaveTextContent('C9002')
    expect(rows[0]).toHaveTextContent('$14,500.00')
    expect(rows[0]).toHaveTextContent('Low confidence')
    expect(rows[0]).toHaveTextContent('Hold: Shared claim number')
    expect(rows[0]).toHaveTextContent('Awaiting evidence')
    // The signal cells say which signals the AI relied on, side by side with other cases.
    expect(within(rows[0]!).getByRole('img')).toHaveAccessibleName(
      'Duplicate billing Yes (Drives the call), Visits per week 9 a week (Supports), Weekend billing 32% (Supports)',
    )
  })

  it('lists only the cases that need a full look and sends Quick review to its own page', async () => {
    go('#/queue')
    render(<WorkspaceApp client={stubApiClient({ getQueue: vi.fn().mockResolvedValue(examples.queueFixture) })} />)

    const tables = await screen.findAllByRole('table')
    const listed = tables.flatMap((table) => within(table).getAllByRole('row').slice(1))
    expect(listed.map((row) => within(row).getAllByRole('link')[0]!.textContent)).toEqual([
      'C9001',
      'C9002',
      'C9003',
    ])
    const quick = screen.getByRole('region', { name: 'Quick review' })
    expect(within(quick).getByRole('link', { name: 'Open Quick review →' })).toHaveAttribute(
      'href',
      '#/quick-review',
    )
    // Still one click away: the folded list links every Quick review case.
    expect(within(quick).getByRole('link', { name: 'C9004' })).toHaveAttribute('href', '#/cases/C9004')
  })
})

describe('CaseView', () => {
  it('shows the claim amount the API sends as a decimal string in the case header', async () => {
    const amount: EvidenceItem = {
      citation: {
        case_id: 'C9002',
        citation_id: 'E:C9002:claim_amount_usd',
        kind: 'E',
        label: 'Claim amount (USD)',
      },
      label: 'Claim amount (USD)',
      value: '47846.00',
      value_status: 'present',
    }
    const detail = {
      ...examples.caseDetailFixture,
      evidence: [...examples.caseDetailFixture.evidence, amount],
    }
    go('#/cases/C9002')
    render(<WorkspaceApp client={caseClient({ getCase: vi.fn().mockResolvedValue(detail) })} />)

    const title = await screen.findByRole('heading', { name: /C9002/, level: 2 })
    expect(title.closest('section')).toHaveTextContent('$47,846.00')
  })

  it('shows the call, holds and a missing value as missing, never as zero', async () => {
    go('#/cases/C9002')
    render(<WorkspaceApp client={caseClient()} />)

    expect(await screen.findByRole('heading', { name: /C9002/, level: 2 })).toBeInTheDocument()
    expect(screen.getByText('Needs verification')).toBeInTheDocument()
    expect(screen.getByText('Safety holds').closest('.notice')).toHaveTextContent('Shared claim number')
    const peer = screen.getByText('Billing vs. peers').closest('summary')!
    expect(peer).toHaveTextContent('Missing')
    expect(peer).toHaveTextContent('Needs checking')
    const trust = screen.getByRole('region', { name: 'Trust and limits' })
    expect(trust).toHaveTextContent('Not checked, so unknown rather than clean')
    // The call and confidence say what they mean, so the label can be checked against it.
    expect(trust).toHaveTextContent('Needs verification: A record decides between an innocent')
    expect(trust).toHaveTextContent('the signals conflict, the call rests on one signal')
    expect(trust).toHaveTextContent('Payment records (not connected)')
    expect(trust).toHaveTextContent('Investigator uploads (nothing supplied yet)')
  })

  it('leads with the concern threads, then each signal with its position and the AI use', async () => {
    go('#/cases/C9002')
    render(<WorkspaceApp client={caseClient()} />)

    const { draft } = examples.assessmentDetailFixture.assessment
    const thread = draft!.concern_threads[0]!
    const threads = await screen.findByRole('region', { name: 'Why the AI flagged this' })
    expect(threads).toHaveTextContent(`Strong ${thread.title}`)
    expect(threads).toHaveTextContent(thread.innocent_explanation)
    expect(screen.getByText(`Strongest concern: ${thread.title} (strong)`)).toBeInTheDocument()

    const duplicate = screen.getByText('Duplicate billing', { selector: '.signal-name' }).closest('summary')!
    expect(duplicate).toHaveTextContent('Yes')
    expect(duplicate).toHaveTextContent('Set on 2 of 4 in-home cases')
    expect(duplicate).toHaveTextContent('Drives the call')
    expect(duplicate.closest('details')).toHaveTextContent(draft!.signal_weighting[0]!.reason)
    const visits = screen.getByText('Visits per week', { selector: '.signal-name' }).closest('summary')!
    expect(visits).toHaveTextContent('Higher than 2 of 3 other in-home cases · median 7 a week')
    // Signals the AI did not rely on start folded away; no cutoff is ever shown.
    expect(screen.queryByText('Prior claims, 12 months')).not.toBeInTheDocument()
    fireEvent.click(
      screen.getByRole('button', { name: 'Show 6 more signals (discounted or not weighed)' }),
    )
    expect(screen.getByText('Prior claims, 12 months').closest('summary')).toHaveTextContent(
      'Discounted',
    )
    expect(document.body).not.toHaveTextContent(/checklist|Watch|Elevated/i)
  })

  it('opens a citation beside the case and labels public guidance as not evidence', async () => {
    go('#/cases/C9002')
    render(<WorkspaceApp client={caseClient()} />)

    const [evidence] = await screen.findAllByRole('button', { name: 'Duplicate billing: Yes' })
    fireEvent.click(evidence!)
    expect(
      await screen.findByText('Case evidence, as supplied by the referral file.'),
    ).toBeInTheDocument()

    go('#/cases/C9002/reasoning')
    fireEvent.click(await screen.findByText(/passage retrieved/))
    fireEvent.click(screen.getAllByRole('button', { name: 'Test publisher: Section 1' })[0]!)
    const panel = await screen.findByRole('complementary', { name: /K:/ })
    await waitFor(() => expect(panel).toHaveTextContent('never proves a fact about this case'))
    expect(panel).toHaveTextContent(examples.citationPassage.passage!.text.slice(0, 40))
  })

  it('blocks closing a held case on screen and lists why', async () => {
    go('#/cases/C9002/decision')
    render(<WorkspaceApp client={caseClient()} />)

    const close = await screen.findByRole('radio', { name: 'No further SIU work' })
    expect(close).toBeDisabled()
    expect(screen.getByText(/No further SIU work is blocked/).closest('.notice')).toHaveTextContent(
      'Shared claim number',
    )
  })

  it('saves a decision against the assessment on screen and reloads the review and queue', async () => {
    go('#/cases/C9002/decision')
    const decideCase = vi.fn().mockResolvedValue({
      ...examples.caseReview.dispositions[0],
      status: 'escalated_for_review',
    })
    const getReview = vi.fn().mockResolvedValue(examples.caseReview)
    const getQueue = vi.fn().mockResolvedValue(examples.queueFixture)
    render(<WorkspaceApp client={caseClient({ decideCase, getReview, getQueue })} />)

    fireEvent.click(await screen.findByRole('radio', { name: 'Escalated for review' }))
    fireEvent.change(screen.getByLabelText('Reason'), { target: { value: 'Signals agree.' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save decision' }))

    await waitFor(() => expect(getReview).toHaveBeenCalledTimes(2))
    // The sidebar queue reloads too, so the new status shows without leaving the case.
    await waitFor(() => expect(getQueue).toHaveBeenCalledTimes(2))
    expect(decideCase).toHaveBeenCalledWith('C9002', {
      expected_assessment_id: C9002_V1,
      status: 'escalated_for_review',
      reason: 'Signals agree.',
      source: 'case_detail',
      confirmed: false,
    })
  })

  it('says nothing was saved when the assessment changed and offers a refresh', async () => {
    go('#/cases/C9002/decision')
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

  it('merges the case for and against into the competing hypotheses', async () => {
    go('#/cases/C9002/reasoning')
    render(<WorkspaceApp client={caseClient()} />)

    const why = await screen.findByRole('region', { name: 'Competing hypotheses' })
    const { draft } = examples.assessmentDetailFixture.assessment
    const items = within(why).getAllByRole('listitem')
    const concerning = items.find((li) => li.textContent?.startsWith('Concerning'))!
    const legitimate = items.find((li) => li.textContent?.startsWith('Legitimate'))!
    expect(concerning).toHaveTextContent(`Case for a concern: ${draft!.case_for.text}`)
    expect(legitimate).toHaveTextContent(`Case against a concern: ${draft!.case_against.text}`)
    expect(why).toHaveTextContent('None is verified')
  })

  it('shows the deciding record for each explanation and how guidance was retrieved', async () => {
    go('#/cases/C9002/reasoning')
    render(<WorkspaceApp client={caseClient()} />)
    const { draft } = examples.assessmentDetailFixture.assessment
    expect(await screen.findByRole('region', { name: 'Competing hypotheses' })).toHaveTextContent(
      `Evidence needed to test this hypothesis: ${draft!.hypotheses[0]!.deciding_record}`,
    )
    expect(screen.getByRole('region', { name: 'Public guidance used' })).toHaveTextContent(
      'Keyword search only (embedding not configured)',
    )
  })

  it('preselects the status the AI action suggests, leaving the choice to the investigator', async () => {
    go('#/cases/C9002/decision')
    render(<WorkspaceApp client={caseClient()} />)

    expect(await screen.findByRole('radio', { name: 'Awaiting evidence' })).toBeChecked()
    expect(screen.getByText(/recommended action suggests/)).toHaveTextContent('Awaiting evidence')
  })

  it('rejects a finding only with a reason, against the assessment on screen', async () => {
    go('#/cases/C9002')
    const decideFinding = vi.fn().mockResolvedValue(examples.caseReview.finding_decisions[0])
    const getReview = vi.fn().mockResolvedValue({ ...examples.caseReview, finding_decisions: [] })
    render(<WorkspaceApp client={caseClient({ decideFinding, getReview })} />)

    fireEvent.click(await screen.findByRole('button', { name: 'Reject…' }))
    const reject = screen.getByRole('button', { name: 'Reject finding' })
    expect(reject).toBeDisabled()
    fireEvent.change(screen.getByLabelText('Why is this interpretation wrong?'), {
      target: { value: 'Visits match the plan.' },
    })
    fireEvent.click(reject)

    await waitFor(() => expect(getReview).toHaveBeenCalledTimes(2))
    expect(decideFinding).toHaveBeenCalledWith('C9002', 'f1', {
      expected_assessment_id: C9002_V1,
      verdict: 'rejected',
      reason: 'Visits match the plan.',
    })
  })

  it('shows a saved verdict and accepts a finding without a reason', async () => {
    go('#/cases/C9002')
    const decideFinding = vi.fn().mockResolvedValue({})
    render(<WorkspaceApp client={caseClient({ decideFinding })} />)

    const why = await screen.findByRole('region', { name: "Confirm the AI's findings" })
    expect(why).toHaveTextContent(`Rejected: ${examples.caseReview.finding_decisions[0]!.reason}`)
    fireEvent.click(within(why).getByRole('button', { name: 'Accept' }))

    await waitFor(() =>
      expect(decideFinding).toHaveBeenCalledWith('C9002', 'f1', {
        expected_assessment_id: C9002_V1,
        verdict: 'accepted',
        reason: null,
      }),
    )
  })

  it('shows saved notes as the investigator report and the decision history', async () => {
    go('#/cases/C9002/decision')
    render(<WorkspaceApp client={caseClient()} />)

    const review = await screen.findByRole('region', { name: 'Review' })
    expect(review).toHaveTextContent("Investigator's report")
    expect(review).toHaveTextContent(examples.caseReview.notes[0]!.text)
    expect(review).toHaveTextContent(`based on ${C9002_V1}`)
  })

  it('edits the records-request template and saves it as a version', async () => {
    go('#/cases/C9002/decision')
    const saveRecordsRequest = vi.fn().mockResolvedValue({
      ...examples.recordsRequestTemplate,
      origin: 'edited',
      version: 1,
      saved_by: 'Local investigator',
      saved_at: '2026-01-16T09:00:00Z',
    })
    render(<WorkspaceApp client={caseClient({ saveRecordsRequest })} />)

    fireEvent.click(await screen.findByRole('button', { name: 'Edit' }))
    const editor = screen.getByLabelText('Records request (Markdown)')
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
    finding_decisions: [],
  }
  const queue = {
    ...examples.queueFixture,
    items: examples.queueFixture.items.map((item) =>
      item.case_id === 'C9004' ? { ...item, review_status: 'not_started' as const } : item,
    ),
  }

  const quickAssessment = assessmentFor(queue.items.find((item) => item.case_id === 'C9004')!.assessment)

  it('shows the strongest concern the AI ranked lower, and says why a held case is absent', async () => {
    go('#/quick-review')
    render(
      <WorkspaceApp
        client={stubApiClient({
          getQueue: vi.fn().mockResolvedValue(queue),
          getReview: vi.fn().mockResolvedValue(eligible),
          getAssessment: vi.fn().mockResolvedValue(quickAssessment),
        })}
      />,
    )

    const concern = quickAssessment.assessment.draft!.hypotheses.find((h) => h.kind === 'concerning')!
    expect(await screen.findByText(concern.explanation)).toBeInTheDocument()
    expect(screen.getByText('We do not know why the original system flagged this case.')).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText("Why isn't a case here?"), { target: { value: 'c9002' } })
    expect(screen.getByText(/C9002 is in Verify next, not Quick review/)).toHaveTextContent(
      'Shared claim number',
    )
  })

  it('shows every signal value and opens its source without leaving Quick Review', async () => {
    go('#/quick-review')
    const citationId = quickAssessment.assessment.draft?.case_against.evidence_ids[0]
    const evidence = quickAssessment.assessment.evidence.find(
      (item) => item.citation.citation_id === citationId,
    )
    if (!citationId || !evidence) throw new Error('Quick Review fixture needs cited evidence')
    const openCitation = vi.fn().mockResolvedValue({
      citation: evidence.citation,
      evidence,
      document_page: null,
      passage: null,
    })
    render(
      <WorkspaceApp
        client={stubApiClient({
          getQueue: vi.fn().mockResolvedValue(queue),
          getReview: vi.fn().mockResolvedValue(eligible),
          getAssessment: vi.fn().mockResolvedValue(quickAssessment),
          resolveCitation: openCitation,
        })}
      />,
    )

    // The signal the AI's case against closing rests on is marked as cited.
    const tile = await screen.findByTitle(new RegExp(`^${citationId} · `))
    expect(tile).toHaveTextContent('Duplicate billingNoNot weighed · cited')
    // Each tile says where its value sits among same-setting cases, never a cutoff.
    expect(tile).toHaveAttribute('title', expect.stringMatching(/Set on \d+ of \d+/))
    expect(screen.getByTitle(/^E:C9004:amount_vs_peer_avg_pct/)).toHaveTextContent('7% below')
    fireEvent.click(tile)

    const panel = screen.getByRole('complementary', { name: `Source ${citationId}` })
    expect(await within(panel).findByRole('heading', { name: evidence.label })).toBeInTheDocument()
    expect(openCitation).toHaveBeenCalledWith('C9004', citationId, expect.any(AbortSignal))
    expect(window.location.hash).toBe('#/quick-review')
  })

  it('only closes after the investigator enters a reason', async () => {
    go('#/quick-review')
    const decideCase = vi.fn().mockResolvedValue({ ...examples.quickClose, second_look: true })
    render(
      <WorkspaceApp
        client={stubApiClient({
          getQueue: vi.fn().mockResolvedValue(queue),
          getReview: vi.fn().mockResolvedValue(eligible),
          getAssessment: vi.fn().mockResolvedValue(quickAssessment),
          decideCase,
        })}
      />,
    )

    expect(await screen.findByRole('heading', { name: /C9004/ })).toBeInTheDocument()
    expect(screen.queryByText('C9002')).not.toBeInTheDocument()
    const reason = screen.getByRole('textbox', { name: 'Closure reason' })
    const close = screen.getByRole('button', { name: 'Agree: close, no further SIU work' })
    expect(reason).toHaveValue('')
    expect(close).toBeDisabled()
    fireEvent.change(reason, { target: { value: '  a  ' } })
    expect(close).toBeDisabled()
    expect(screen.getByText('Pick a reason above or write your own to close this case.')).toBeInTheDocument()
    expect(decideCase).not.toHaveBeenCalled()
    fireEvent.change(reason, { target: { value: '  Checked the supplied billing values.  ' } })
    fireEvent.click(close)

    expect(await screen.findByRole('status')).toHaveTextContent("marked for a supervisor's second look")
    expect(decideCase).toHaveBeenCalledWith(
      'C9004',
      expect.objectContaining({
        reason: 'Checked the supplied billing values.',
        source: 'quick_review',
        confirmed: true,
        status: 'no_further_siu_work',
      }),
    )
    expect(screen.getByText('No cases are waiting in Quick review.')).toBeInTheDocument()
  })

  it('refreshes the queue when a newer assessment makes a quick-review write stale', async () => {
    go('#/quick-review')
    const getQueue = vi.fn().mockResolvedValueOnce(queue).mockResolvedValue({
      ...queue,
      items: queue.items.map((item) =>
        item.case_id === 'C9004' ? { ...item, lane: 'priority_review' } : item,
      ),
    })
    const decideCase = vi.fn().mockRejectedValue(
      new ApiRequestError({
        code: 'stale_assessment',
        message: 'A newer version exists.',
        status: 409,
        requestId: null,
        retryable: false,
      }),
    )
    render(
      <WorkspaceApp
        client={stubApiClient({
          getQueue,
          getReview: vi.fn().mockResolvedValue(eligible),
          getAssessment: vi.fn().mockResolvedValue(quickAssessment),
          decideCase,
        })}
      />,
    )

    fireEvent.change(await screen.findByRole('textbox', { name: 'Closure reason' }), {
      target: { value: 'Checked the billed lines.' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Agree: close, no further SIU work' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Refresh the case' }))

    expect(await screen.findByText('No cases are waiting in Quick review.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Agree: close, no further SIU work' })).not.toBeInTheDocument()
  })

  it('fills the closure reason from a suggestion that names what was checked', async () => {
    go('#/quick-review')
    render(
      <WorkspaceApp
        client={stubApiClient({
          getQueue: vi.fn().mockResolvedValue(queue),
          getReview: vi.fn().mockResolvedValue(eligible),
          getAssessment: vi.fn().mockResolvedValue(quickAssessment),
        })}
      />,
    )

    const reason = await screen.findByRole('textbox', { name: 'Closure reason' })
    const suggestions = within(screen.getByRole('group', { name: 'Suggested reasons' }))
    // Each suggestion says plainly that the investigator agrees; the first names this case's values.
    const checked = suggestions.getAllByRole('button', { name: /^I agree with the AI: low risk\./ })[0]!
    const flags = 'I agree with the AI: low risk. No duplicate or overlapping billing, no safety hold.'
    fireEvent.click(checked)
    fireEvent.click(suggestions.getByRole('button', { name: flags }))
    expect(reason).toHaveValue(`${checked.textContent} ${flags}`)
    // A picked reason is not added twice, and the box stays editable.
    expect(checked).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Agree: close, no further SIU work' })).toBeEnabled()
  })

  it('moves a case to Verify next only with a reason', async () => {
    go('#/quick-review')
    const moveToVerifyNext = vi.fn().mockResolvedValue({})
    render(
      <WorkspaceApp
        client={stubApiClient({
          getQueue: vi.fn().mockResolvedValue(queue),
          getReview: vi.fn().mockResolvedValue(eligible),
          getAssessment: vi.fn().mockResolvedValue(quickAssessment),
          moveToVerifyNext,
        })}
      />,
    )

    fireEvent.click(await screen.findByRole('button', { name: 'Disagree: move to the queue' }))
    const move = screen.getByRole('button', { name: 'Move it' })
    expect(move).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: 'I disagree with the AI: I need records before closing this.' }))
    expect(screen.getByLabelText('Why do you disagree with the low-risk call?')).toHaveValue(
      'I disagree with the AI: I need records before closing this.',
    )
    fireEvent.change(screen.getByLabelText('Why do you disagree with the low-risk call?'), {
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
