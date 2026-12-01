import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { MutationObserver } from '@tanstack/react-query'
import { ApiError } from './api/client'
import { isAuthError, queryClient } from './queryClient'
import { authSession } from './features/auth/authSession'

describe('isAuthError', () => {
  it('treats a 401 ApiError as an auth error', () => {
    expect(isAuthError(new ApiError('nope', 401))).toBe(true)
  })

  it('treats a 403 ApiError as an auth error', () => {
    expect(isAuthError(new ApiError('nope', 403))).toBe(true)
  })

  it('does not treat a 404 or 500 ApiError as an auth error', () => {
    expect(isAuthError(new ApiError('missing', 404))).toBe(false)
    expect(isAuthError(new ApiError('broken', 500))).toBe(false)
  })

  it('does not treat a plain Error or non-error value as an auth error', () => {
    expect(isAuthError(new Error('network down'))).toBe(false)
    expect(isAuthError(undefined)).toBe(false)
  })
})

describe('queryClient error handling', () => {
  beforeEach(() => {
    authSession.store.setState({ kind: 'signedIn', email: 'vedant@example.com' }, true)
  })

  afterEach(() => {
    queryClient.clear()
  })

  function failQuery(status: number) {
    return queryClient
      .fetchQuery({
        queryKey: ['failing', status],
        queryFn: () => Promise.reject(new ApiError('failed', status)),
        retry: false,
      })
      .catch(() => {})
  }

  it('expires the session when a query gets a 401', async () => {
    await failQuery(401)

    expect(authSession.store.getState()).toEqual({ kind: 'signedOut', reason: { code: 'expired' } })
  })

  it('expires the session when a mutation gets a 401', async () => {
    const observer = new MutationObserver(queryClient, {
      mutationFn: () => Promise.reject(new ApiError('failed', 401)),
    })

    await observer.mutate().catch(() => {})

    expect(authSession.store.getState()).toEqual({ kind: 'signedOut', reason: { code: 'expired' } })
  })

  it('leaves the session alone on a 404', async () => {
    await failQuery(404)

    expect(authSession.store.getState().kind).toBe('signedIn')
  })

  it('leaves the session alone on a 403, which is the Origin check and not the session', async () => {
    await failQuery(403)

    expect(authSession.store.getState().kind).toBe('signedIn')
  })
})
