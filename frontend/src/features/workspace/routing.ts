import { useEffect, useState } from 'react'

import type { Lane } from '../../api/types'
import { LANE_ORDER } from './labels'

export type QueueFilter = { lane?: Lane; judgment?: boolean }

/** The case page's sections, each with its own link. */
export const CASE_TABS = ['overview', 'reasoning', 'documents', 'decision'] as const
export type CaseTab = (typeof CASE_TABS)[number]

// Links saved before the sections were merged still open the section that now holds them.
const OLD_TABS: Record<string, CaseTab> = {
  evidence: 'reasoning',
  findings: 'overview',
  history: 'decision',
}

export type Route =
  | { view: 'briefing' }
  | { view: 'queue'; filter: QueueFilter }
  | { view: 'case'; caseId: string; tab: CaseTab }
  | { view: 'quick-review' }
  | { view: 'signal-guide' }

const CASE_ID = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/

/** Hash routes keep links shareable and survive a refresh without a server-side router. */
export function parseRoute(hash: string): Route {
  const [path = '', query = ''] = hash.replace(/^#/, '').split('?')
  const parts = path.split('/').filter(Boolean)
  if (parts[0] === 'queue') {
    const params = new URLSearchParams(query)
    const lane = params.get('lane')
    const filter: QueueFilter = {}
    const matched = LANE_ORDER.find((value) => value === lane)
    if (matched) filter.lane = matched
    if (params.get('filter') === 'judgment') filter.judgment = true
    return { view: 'queue', filter }
  }
  if (parts[0] === 'cases' && parts[1] && CASE_ID.test(parts[1])) {
    const tab = CASE_TABS.find((value) => value === parts[2]) ?? OLD_TABS[parts[2] ?? ''] ?? 'overview'
    return { view: 'case', caseId: parts[1], tab }
  }
  if (parts[0] === 'quick-review') return { view: 'quick-review' }
  if (parts[0] === 'signal-guide') return { view: 'signal-guide' }
  return { view: 'briefing' }
}

export function routeHref(route: Route): string {
  switch (route.view) {
    case 'briefing':
      return '#/'
    case 'quick-review':
      return '#/quick-review'
    case 'signal-guide':
      return '#/signal-guide'
    case 'case':
      return `#/cases/${encodeURIComponent(route.caseId)}${route.tab === 'overview' ? '' : `/${route.tab}`}`
    case 'queue': {
      const params = new URLSearchParams()
      if (route.filter.lane) params.set('lane', route.filter.lane)
      if (route.filter.judgment) params.set('filter', 'judgment')
      const query = params.toString()
      return query ? `#/queue?${query}` : '#/queue'
    }
  }
}

export const caseHref = (caseId: string, tab: CaseTab = 'overview') =>
  routeHref({ view: 'case', caseId, tab })
export const queueHref = (filter: QueueFilter = {}) => routeHref({ view: 'queue', filter })
export const quickReviewHref = () => routeHref({ view: 'quick-review' })
export const signalGuideHref = () => routeHref({ view: 'signal-guide' })
/** Quick review cases are worked on their own page, so that lane links there, not the queue. */
export const laneHref = (lane: Lane) =>
  lane === 'quick_review' ? quickReviewHref() : queueHref({ lane })

export function useHashRoute(): Route {
  const [route, setRoute] = useState(() => parseRoute(window.location.hash))
  useEffect(() => {
    const onChange = () => setRoute(parseRoute(window.location.hash))
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])
  return route
}
