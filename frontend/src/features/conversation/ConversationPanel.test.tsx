import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { ApiRequestError } from '../../api/errors'
import type { ChatMessage, ChatThread } from '../../api/types'
import { stubApiClient } from '../../test/apiClient'
import { ConversationPanel } from './ConversationPanel'

const V1 = 'asm_C9002_v1'
const AT = '2026-01-15T09:30:00Z'

const question: ChatMessage = {
  message_id: 'msg-1',
  role: 'investigator',
  text: 'Why High?',
  assessment_id: V1,
  reply_kind: null,
  citations: [],
  document_ids: [],
  suggested_step: null,
  sources_checked: [],
  created_at: AT,
}
const answer: ChatMessage = {
  message_id: 'msg-2',
  role: 'assistant',
  text: 'The duplicate flag drove the call.',
  assessment_id: V1,
  reply_kind: 'answer',
  citations: [
    {
      citation_id: 'E:C9002:duplicate_service_billed',
      kind: 'E',
      label: 'Duplicate service billed: Yes',
      case_id: 'C9002',
    },
  ],
  sources_checked: [
    {
      source_id: 'payments',
      kind: 'payments',
      display_name: 'Payments',
      status: 'unavailable',
      reason_code: 'not_connected',
    },
  ],
  document_ids: [],
  suggested_step: null,
  created_at: AT,
}

function thread(messages: ChatMessage[], enabled = true): ChatThread {
  return {
    case_id: 'C9002',
    messages,
    live_ai: enabled
      ? { enabled: true, model: 'test-model', reason_code: null }
      : { enabled: false, model: null, reason_code: 'missing_api_key' },
  }
}

function renderPanel(
  overrides: Parameters<typeof stubApiClient>[0],
  onAssessmentChanged = vi.fn(),
) {
  const onOpenCitation = vi.fn()
  render(
    <ConversationPanel
      client={stubApiClient(overrides)}
      caseId="C9002"
      assessmentId={V1}
      onOpenCitation={onOpenCitation}
      onAssessmentChanged={onAssessmentChanged}
    />,
  )
  return { onOpenCitation, onAssessmentChanged }
}

describe('ConversationPanel', () => {
  it('shows saved replies with citations and unconnected sources', async () => {
    const { onOpenCitation } = renderPanel({
      getChat: vi.fn().mockResolvedValue(thread([question, answer])),
    })

    fireEvent.click(
      await screen.findByRole('button', {
        name: 'Duplicate service billed: Yes',
      }),
    )

    expect(onOpenCitation).toHaveBeenCalledWith('E:C9002:duplicate_service_billed')
    // The question is not about payments, so the payments gap is not repeated here.
    expect(screen.queryByText(/Payments \(not connected\)/)).not.toBeInTheDocument()
  })

  it('names an unconnected source the question depends on and hides raw citation IDs', async () => {
    renderPanel({
      getChat: vi.fn().mockResolvedValue(
        thread([
          { ...question, text: 'Were the payments checked?' },
          { ...answer, text: 'The duplicate flag is set (E:C9002:duplicate_service_billed).' },
        ]),
      ),
    })

    expect(await screen.findByText('The duplicate flag is set.')).toBeInTheDocument()
    expect(screen.getByText(/Payments \(not connected\)/)).toBeInTheDocument()
  })

  it('keeps the question after a failed reply so it can be retried', async () => {
    const failure = new ApiRequestError({
      code: 'upstream_timeout',
      message: 'The AI service took too long to respond. Try again.',
      status: 504,
      requestId: 'req_abc12345',
      retryable: true,
    })
    const sendChat = vi
      .fn()
      .mockRejectedValueOnce(failure)
      .mockResolvedValueOnce({ question, reply: answer })
    renderPanel({ getChat: vi.fn().mockResolvedValue(thread([])), sendChat })

    const box = await screen.findByLabelText('Your question')
    fireEvent.change(box, { target: { value: 'Why High?' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('req_abc12345')
    expect(box).toHaveValue('Why High?')
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    expect(await screen.findByText('The duplicate flag drove the call.')).toBeInTheDocument()
    expect(sendChat).toHaveBeenLastCalledWith('C9002', {
      message: 'Why High?',
      assessmentId: V1,
      documentIds: [],
    })
  })

  it('sends an uploaded document with the next question', async () => {
    const uploadDocument = vi.fn().mockResolvedValue({
      duplicate: false,
      document: { document_id: 'doc-1', title: 'Corrected invoice', warnings: [] },
    })
    const sendChat = vi.fn().mockResolvedValue({ question, reply: answer })
    renderPanel({ getChat: vi.fn().mockResolvedValue(thread([])), uploadDocument, sendChat })

    const file = new File(['%PDF'], 'invoice.pdf', { type: 'application/pdf' })
    fireEvent.change(await screen.findByLabelText(/Attach a document/), {
      target: { files: [file] },
    })
    expect(await screen.findByText(/Corrected invoice \(doc-1\)/)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Your question'), { target: { value: 'Does it help?' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))

    expect(await screen.findByText('The duplicate flag drove the call.')).toBeInTheDocument()
    expect(sendChat).toHaveBeenCalledWith('C9002', {
      message: 'Does it help?',
      assessmentId: V1,
      documentIds: ['doc-1'],
    })
    expect(screen.queryByText(/Corrected invoice \(doc-1\)/)).not.toBeInTheDocument()
  })

  it('stays readable but disabled when live AI is off', async () => {
    renderPanel({
      getChat: vi.fn().mockResolvedValue(thread([question, answer], false)),
    })

    expect(await screen.findByText('Why High?')).toBeInTheDocument()
    expect(screen.getByLabelText('Your question')).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Reassess with current evidence' })).toBeDisabled()
  })

  it('shrinks to a note when live AI is off and nothing was asked', async () => {
    renderPanel({ getChat: vi.fn().mockResolvedValue(thread([], false)) })

    expect(await screen.findByRole('note')).toHaveTextContent('Live AI is off')
    expect(screen.queryByLabelText('Your question')).not.toBeInTheDocument()
  })

  it('reports the newer version after a stale reassessment', async () => {
    const stale = new ApiRequestError({
      code: 'stale_assessment',
      message: 'The case changed since you opened it. Refresh and try again.',
      status: 409,
      requestId: 'req_stale001',
      retryable: false,
      details: { current_assessment_id: 'asm_C9002_v2' },
    })
    const { onAssessmentChanged } = renderPanel({
      getChat: vi.fn().mockResolvedValue(thread([])),
      reassess: vi.fn().mockRejectedValue(stale),
    })

    fireEvent.click(
      await screen.findByRole('button', {
        name: 'Reassess with current evidence',
      }),
    )

    expect(await screen.findByRole('alert')).toHaveTextContent('The case changed')
    expect(onAssessmentChanged).toHaveBeenCalledWith('asm_C9002_v2')
  })
})
