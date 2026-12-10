import { createApiClient, type ApiClient } from './api/client'
import { ConversationPanel } from './features/conversation/ConversationPanel'
import { RuntimeStatus } from './features/runtime/RuntimeStatus'
import { WorkspaceApp } from './features/workspace/WorkspaceApp'

// Created once at module load; tests pass their own client instead.
const defaultClient = createApiClient()

export default function App({ client = defaultClient }: { client?: ApiClient }) {
  return (
    <div className="app-shell">
      <header className="app-header">
        <h1>Junior AI Investigator</h1>
        <p>Prepared referral reviews for investigators. The AI drafts; you decide.</p>
      </header>
      <main>
        <RuntimeStatus client={client} />
        <WorkspaceApp
          client={client}
          conversationSlot={(props) => <ConversationPanel client={client} {...props} />}
        />
      </main>
    </div>
  )
}
