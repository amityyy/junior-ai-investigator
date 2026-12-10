import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'

import { ApiRequestError } from '../../api/errors'

export type Resource<T> =
  | { status: 'loading' }
  | { status: 'ready'; data: T }
  | { status: 'error'; error: ApiRequestError }

/** Load one API resource with abort-on-unmount and a manual reload. `key` re-triggers it. */
export function useResource<T>(
  load: (signal: AbortSignal) => Promise<T>,
  key: string,
  { keepPrevious = false }: { keepPrevious?: boolean } = {},
): { resource: Resource<T>; reload: () => void } {
  const [attempt, setAttempt] = useState(0)
  const requestKey = `${key}#${attempt}`
  const [settled, setSettled] = useState<{ key: string; resource: Resource<T> } | null>(null)
  // The latest loader, so a new closure each render does not refetch on its own.
  const loadRef = useRef(load)
  useLayoutEffect(() => {
    loadRef.current = load
  })

  useEffect(() => {
    const controller = new AbortController()
    loadRef.current(controller.signal)
      .then((data) => setSettled({ key: requestKey, resource: { status: 'ready', data } }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        setSettled({
          key: requestKey,
          resource: { status: 'error', error: toApiRequestError(error) },
        })
      })
    return () => controller.abort()
  }, [requestKey])

  const reload = useCallback(() => setAttempt((value) => value + 1), [])
  // A result for an older key is stale: show loading until the current request settles,
  // unless the caller keeps the last good data on screen while it reloads.
  const resource: Resource<T> =
    settled?.key === requestKey
      ? settled.resource
      : keepPrevious && settled?.resource.status === 'ready'
        ? settled.resource
        : { status: 'loading' }
  return { resource, reload }
}

export function toApiRequestError(error: unknown): ApiRequestError {
  if (error instanceof ApiRequestError) return error
  return new ApiRequestError({
    code: 'unexpected_response',
    message: 'Something went wrong while contacting the API.',
    status: null,
    requestId: null,
    retryable: true,
  })
}
