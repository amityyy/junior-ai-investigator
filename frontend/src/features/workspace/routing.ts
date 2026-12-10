import { useEffect, useState } from 'react'

import type { Lane } from '../../api/types'
import { LANE_ORDER } from './labels'

export type QueueFilter = { lane?: Lane; disagreements?: boolean }

/** The case page's sections, each with its own link. */
export const CASE_TABS = ['overview', 'evidence', 'findings', 'documents', 'history'] as const
export type CaseTab = (typeof CASE_TABS)[number]

export type Route =
  | { view: 'briefing' }
  | { view: 'queue'; filter: QueueFilter }
  | { view: 'case'; caseId: string; tab: CaseTab }
  | { view: 'quick-review' }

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
    if (params.get('filter') === 'disagreements') filter.disagreements = true
    return { view: 'queue', filter }
  }
  if (parts[0] === 'cases' && parts[1] && CASE_ID.test(parts[1])) {
    const tab = CASE_TABS.find((value) => value === parts[2]) ?? 'overview'
    return { view: 'case', caseId: parts[1], tab }
  }
  if (parts[0] === 'quick-review') return { view: 'quick-review' }
  return { view: 'briefing' }
}

export function routeHref(route: Route): string {
  switch (route.view) {
    case 'briefing':
      return '#/'
    case 'quick-review':
      return '#/quick-review'
    case 'case':
      return `#/cases/${encodeURIComponent(route.caseId)}${route.tab === 'overview' ? '' : `/${route.tab}`}`
    case 'queue': {
      const params = new URLSearchParams()
      if (route.filter.lane) params.set('lane', route.filter.lane)
      if (route.filter.disagreements) params.set('filter', 'disagreements')
      const query = params.toString()
      return query ? `#/queue?${query}` : '#/queue'
    }
  }
}

export const caseHref = (caseId: string, tab: CaseTab = 'overview') =>
  routeHref({ view: 'case', caseId, tab })
export const queueHref = (filter: QueueFilter = {}) => routeHref({ view: 'queue', filter })

export function useHashRoute(): Route {
  const [route, setRoute] = useState(() => parseRoute(window.location.hash))
  useEffect(() => {
    const onChange = () => setRoute(parseRoute(window.location.hash))
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])
  return route
}
