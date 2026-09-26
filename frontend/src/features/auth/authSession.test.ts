import { describe, it, expect, vi } from 'vitest'
import type { SupabaseClient } from '@supabase/supabase-js'
import { createAuthSession, type AuthSession, type AuthSessionDeps } from './authSession'

interface FakeSession {
  access_token: string
  user: { email: string | null }
}

type AuthChangeCallback = (event: string, session: FakeSession | null) => void

function sessionWith(token: string, email: string | null = 'vedant@example.com'): FakeSession {
  return { access_token: token, user: { email } }
}

function makeHarness(overrides: Partial<AuthSessionDeps> = {}) {
  const callbacks: AuthChangeCallback[] = []
  const onAuthStateChange = vi.fn((cb: AuthChangeCallback) => {
    callbacks.push(cb)
    return { data: { subscription: { unsubscribe: vi.fn() } } }
  })
  const signInWithPassword = vi.fn().mockResolvedValue({ error: null })
  const signUp = vi.fn().mockResolvedValue({ error: null })
  const createBackendSession = vi.fn<(accessToken: string) => Promise<void>>().mockResolvedValue()
  const client = { auth: { onAuthStateChange, signInWithPassword, signUp } }

  const auth = createAuthSession({
    mode: 'supabase',
    getSupabaseClient: () => client as unknown as SupabaseClient,
    createBackendSession,
    ...overrides,
  })

  const history: AuthSession[] = []
  auth.store.subscribe((state) => history.push(state))

  return {
    auth,
    history,
    onAuthStateChange,
    createBackendSession,
    signInWithPassword,
    signUp,
    emit(event: string, session: FakeSession | null) {
      for (const callback of callbacks) callback(event, session)
    },
  }
}

function deferred() {
  let resolve!: () => void
  let reject!: (error: Error) => void
  const promise = new Promise<void>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

describe('authSession', () => {
  it('opens one supabase subscription however many consumers read the store', () => {
    const h = makeHarness()

    h.auth.store.subscribe(() => {})
    h.auth.store.subscribe(() => {})
    h.auth.start()
    h.auth.start()

    expect(h.onAuthStateChange).toHaveBeenCalledTimes(1)
  })

  it('exchanges the access token for the backend cookie and reports signedIn', async () => {
    const h = makeHarness()
    h.auth.start()

    h.emit('SIGNED_IN', sessionWith('jwt-one', 'vedant@example.com'))

    await vi.waitFor(() =>
      expect(h.auth.store.getState()).toEqual({ kind: 'signedIn', email: 'vedant@example.com' }),
    )
    expect(h.createBackendSession).toHaveBeenCalledWith('jwt-one')
  })

  it('POSTs once per distinct access token', async () => {
    const first = deferred()
    const h = makeHarness()
    h.createBackendSession.mockReturnValueOnce(first.promise)
    h.auth.start()

    h.emit('INITIAL_SESSION', sessionWith('jwt-one'))
    h.emit('SIGNED_IN', sessionWith('jwt-one'))
    first.resolve()
    await vi.waitFor(() => expect(h.auth.store.getState().kind).toBe('signedIn'))

    h.emit('SIGNED_IN', sessionWith('jwt-one'))
    expect(h.createBackendSession).toHaveBeenCalledTimes(1)

    h.emit('TOKEN_REFRESHED', sessionWith('jwt-two'))
    await vi.waitFor(() => expect(h.createBackendSession).toHaveBeenCalledTimes(2))
    expect(h.createBackendSession).toHaveBeenLastCalledWith('jwt-two')
  })

  it('re-POSTs on TOKEN_REFRESHED without dropping back to restoring', async () => {
    const h = makeHarness()
    h.auth.start()

    h.emit('SIGNED_IN', sessionWith('jwt-one'))
    await vi.waitFor(() => expect(h.auth.store.getState().kind).toBe('signedIn'))
    h.emit('TOKEN_REFRESHED', sessionWith('jwt-two'))
    await vi.waitFor(() => expect(h.createBackendSession).toHaveBeenCalledTimes(2))

    expect(h.history.map((state) => state.kind)).toEqual(['signedIn', 'signedIn'])
  })

  it('retries the exchange on the next event after a failed one', async () => {
    const h = makeHarness()
    h.createBackendSession.mockRejectedValueOnce(
      new Error('Could not start a session with the server.'),
    )
    h.auth.start()

    h.emit('SIGNED_IN', sessionWith('jwt-one'))
    await vi.waitFor(() =>
      expect(h.auth.store.getState()).toEqual({
        kind: 'signedOut',
        reason: {
          code: 'exchangeFailed',
          message: 'Could not start a session with the server.',
        },
      }),
    )

    h.emit('SIGNED_IN', sessionWith('jwt-one'))

    await vi.waitFor(() => expect(h.auth.store.getState().kind).toBe('signedIn'))
    expect(h.createBackendSession).toHaveBeenCalledTimes(2)
  })

  it('reports signedOut with no message when supabase has no session', async () => {
    const h = makeHarness()
    h.auth.start()

    h.emit('SIGNED_OUT', null)

    await vi.waitFor(() =>
      expect(h.auth.store.getState()).toEqual({
        kind: 'signedOut',
        reason: { code: 'noSession' },
      }),
    )
    expect(h.createBackendSession).not.toHaveBeenCalled()
  })

  it('turns a burst of 401s into a single transition out of signedIn', async () => {
    const h = makeHarness()
    h.auth.start()
    h.emit('SIGNED_IN', sessionWith('jwt-one'))
    await vi.waitFor(() => expect(h.auth.store.getState().kind).toBe('signedIn'))
    const transitionsBefore = h.history.length

    h.auth.expire()
    h.auth.expire()
    h.auth.expire()

    expect(h.history.length - transitionsBefore).toBe(1)
    expect(h.auth.store.getState()).toEqual({
      kind: 'signedOut',
      reason: { code: 'expired' },
    })
  })

  it('leaves an existing signedOut reason alone when a 401 arrives late', async () => {
    const h = makeHarness()
    h.auth.start()
    h.emit('SIGNED_OUT', null)
    await vi.waitFor(() => expect(h.auth.store.getState().kind).toBe('signedOut'))

    h.auth.expire()

    expect(h.auth.store.getState()).toEqual({
      kind: 'signedOut',
      reason: { code: 'noSession' },
    })
  })

  it('reports notConfigured and subscribes to nothing when supabase has no env vars', () => {
    const h = makeHarness({
      getSupabaseClient: () => {
        throw new Error('VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY must be set to sign in.')
      },
    })

    h.auth.start()

    expect(h.auth.store.getState()).toEqual({
      kind: 'signedOut',
      reason: {
        code: 'notConfigured',
        message: 'VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY must be set to sign in.',
      },
    })
    expect(h.onAuthStateChange).not.toHaveBeenCalled()
  })

  it('is disabled and stays disabled with no backend to hold a session', () => {
    const h = makeHarness({ mode: 'disabled' })

    h.auth.start()
    h.auth.expire()

    expect(h.auth.store.getState()).toEqual({ kind: 'disabled' })
    expect(h.onAuthStateChange).not.toHaveBeenCalled()
    expect(h.createBackendSession).not.toHaveBeenCalled()
  })

  it('rejects signIn with the message supabase gave, without changing state', async () => {
    const h = makeHarness()
    h.signInWithPassword.mockResolvedValue({ error: { message: 'Invalid login credentials' } })
    h.auth.start()

    await expect(h.auth.signIn('vedant@example.com', 'wrong-password')).rejects.toThrow(
      'Invalid login credentials',
    )
    expect(h.signInWithPassword).toHaveBeenCalledWith({
      email: 'vedant@example.com',
      password: 'wrong-password',
    })
    expect(h.auth.store.getState().kind).toBe('restoring')
  })

  it('rejects signUp with the message supabase gave', async () => {
    const h = makeHarness()
    h.signUp.mockResolvedValue({ error: { message: 'User already registered' } })

    await expect(h.auth.signUp('vedant@example.com', 'hunter22')).rejects.toThrow(
      'User already registered',
    )
    expect(h.signUp).toHaveBeenCalledWith({
      email: 'vedant@example.com',
      password: 'hunter22',
    })
  })
})
