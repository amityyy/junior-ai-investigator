import { vi } from 'vitest'

import type { ApiClient } from '../api/client'

/** An ApiClient for tests: pass the methods a test uses; any other call fails loudly. */
export function stubApiClient(overrides: Partial<ApiClient> = {}): ApiClient {
  const unexpected = (name: string) =>
    vi.fn(() => {
      throw new Error(`ApiClient.${name} was called but not stubbed in this test`)
    })
  return {
    getHealth: unexpected('getHealth'),
    getRuntime: unexpected('getRuntime'),
    getQueue: unexpected('getQueue'),
    getCase: unexpected('getCase'),
    listDocuments: unexpected('listDocuments'),
    uploadDocument: unexpected('uploadDocument'),
    getDocument: unexpected('getDocument'),
    getDocumentPage: unexpected('getDocumentPage'),
    documentFileUrl: unexpected('documentFileUrl'),
    getReview: unexpected('getReview'),
    addNote: unexpected('addNote'),
    decideFinding: unexpected('decideFinding'),
    decideCase: unexpected('decideCase'),
    moveToVerifyNext: unexpected('moveToVerifyNext'),
    getRecordsRequest: unexpected('getRecordsRequest'),
    saveRecordsRequest: unexpected('saveRecordsRequest'),
    getAssessment: unexpected('getAssessment'),
    resolveCitation: unexpected('resolveCitation'),
    getAssessmentHistory: unexpected('getAssessmentHistory'),
    getChat: unexpected('getChat'),
    sendChat: unexpected('sendChat'),
    reassess: unexpected('reassess'),
    getSignalGuide: unexpected('getSignalGuide'),
    addSignalGuideNote: unexpected('addSignalGuideNote'),
    ...overrides,
  }
}
