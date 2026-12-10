import { useCallback, useEffect, useState } from 'react'

import type { ApiClient } from '../../api/client'
import { ApiRequestError } from '../../api/errors'
import type { RuntimeInfo } from '../../api/types'

export type RuntimeState =
  | { status: 'loading' }
  | { status: 'ready'; runtime: RuntimeInfo }
  | { status: 'error'; error: ApiRequestError }

/** Load `/api/runtime`, with a manual retry. Aborts the request on unmount. */
export function useRuntimeInfo(client: ApiClient): { state: RuntimeState; reload: () => void } {
  const [state, setState] = useState<RuntimeState>({ status: 'loading' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    client
      .getRuntime(controller.signal)
      .then((runtime) => setState({ status: 'ready', runtime }))
      .catch((error: unknown) => {
        // Ignore results from a request cancelled by unmount or a newer retry.
        if (controller.signal.aborted) return
        setState({ status: 'error', error: toApiRequestError(error) })
      })
    return () => controller.abort()
    // `attempt` is the retry trigger: bumping it re-runs this effect.
  }, [client, attempt])

  const reload = useCallback(() => {
    setState({ status: 'loading' })
    setAttempt((value) => value + 1)
  }, [])

  return { state, reload }
}

function toApiRequestError(error: unknown): ApiRequestError {
  if (error instanceof ApiRequestError) return error
  return new ApiRequestError({
    code: 'unexpected_response',
    message: 'Something went wrong while contacting the API.',
    status: null,
    requestId: null,
    retryable: true,
  })
}
