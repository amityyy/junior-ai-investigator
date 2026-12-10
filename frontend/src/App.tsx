import { createApiClient, type ApiClient } from './api/client'
import { ConversationPanel } from './features/conversation/ConversationPanel'
import { RuntimeStatus } from './features/runtime/RuntimeStatus'
import { WorkspaceApp } from './features/workspace/WorkspaceApp'

// Created once at module load; tests pass their own client instead.
const defaultClient = createApiClient()

export default function App({ client = defaultClient }: { client?: ApiClient }) {
  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <a className="brand" href="#/">
            <span className="brand-mark" aria-hidden="true">
              JI
            </span>
            <span>
              <h1>Junior AI Investigator</h1>
              <p>Prepared referral reviews for investigators. The AI drafts; you decide.</p>
            </span>
          </a>
          <RuntimeStatus client={client} />
        </div>
      </header>
      <main className="app-main">
        <WorkspaceApp
          client={client}
          conversationSlot={(props) => <ConversationPanel client={client} {...props} />}
        />
      </main>
    </>
  )
}
