import type { ApiClient } from '../../api/client'
import { CaseView, type ConversationSlot } from './CaseView'
import { ErrorNotice } from './ErrorNotice'
import { MorningBriefing } from './MorningBriefing'
import { QueueView } from './QueueView'
import { QuickReview } from './QuickReview'
import { SignalGuidePage } from './SignalGuidePage'
import { queueHref, routeHref, signalGuideHref, useHashRoute, type Route } from './routing'
import { useResource } from './useResource'
import './workspace.css'

function QueueScreens({
  client,
  route,
}: {
  client: ApiClient
  route: Exclude<Route, { view: 'case' } | { view: 'signal-guide' }>
}) {
  // Keyed by the route, so returning to a screen shows decisions saved elsewhere.
  const { resource, reload } = useResource(
    (signal) => client.getQueue(signal),
    routeHref(route),
  )
  if (resource.status === 'loading') return <p role="status">Loading the queue…</p>
  if (resource.status === 'error') {
    return <ErrorNotice error={resource.error} title="Cannot load the queue" onRetry={reload} />
  }
  if (route.view === 'queue') return <QueueView queue={resource.data} filter={route.filter} />
  if (route.view === 'quick-review') {
    return <QuickReview client={client} queue={resource.data} onRefreshQueue={reload} />
  }
  return <MorningBriefing queue={resource.data} />
}

/** The investigator workspace: briefing, queue, case, Quick review and the signal guide. */
export function WorkspaceApp({
  client,
  conversationSlot,
}: {
  client: ApiClient
  conversationSlot?: ConversationSlot
}) {
  const route = useHashRoute()
  const current = (view: Route['view']) => (route.view === view ? 'page' : undefined)

  return (
    <div className="workspace">
      <nav className="workspace-nav" aria-label="Workspace">
        <a href="#/" aria-current={current('briefing')}>
          Morning briefing
        </a>
        <a href={queueHref()} aria-current={current('queue')}>
          Queue
        </a>
        <a href="#/quick-review" aria-current={current('quick-review')}>
          Quick review
        </a>
        <a href={signalGuideHref()} aria-current={current('signal-guide')}>
          Signal guide
        </a>
      </nav>
      {route.view === 'signal-guide' ? (
        <SignalGuidePage client={client} />
      ) : route.view === 'case' ? (
        // Keyed by case, so switching cases never shows the previous case's forms.
        <CaseView
          key={route.caseId}
          client={client}
          caseId={route.caseId}
          tab={route.tab}
          conversationSlot={conversationSlot}
        />
      ) : (
        <QueueScreens client={client} route={route} />
      )}
    </div>
  )
}
