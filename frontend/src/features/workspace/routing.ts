import { useEffect, useState } from 'react'

import type { Lane } from '../../api/types'
import { LANE_ORDER } from './labels'

export type QueueFilter = { lane?: Lane; disagreements?: boolean }

export type Route =
  | { view: 'briefing' }
  | { view: 'queue'; filter: QueueFilter }
  | { view: 'case'; caseId: string }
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
    return { view: 'case', caseId: parts[1] }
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
      return `#/cases/${encodeURIComponent(route.caseId)}`
    case 'queue': {
      const params = new URLSearchParams()
      if (route.filter.lane) params.set('lane', route.filter.lane)
      if (route.filter.disagreements) params.set('filter', 'disagreements')
      const query = params.toString()
      return query ? `#/queue?${query}` : '#/queue'
    }
  }
}

export const caseHref = (caseId: string) => routeHref({ view: 'case', caseId })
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
