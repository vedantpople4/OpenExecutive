// @vitest-environment jsdom
import { describe, it, expect, vi } from 'vitest'
import type { SupabaseClient } from '@supabase/supabase-js'
import { ApiError } from '../../api/client'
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
  const signUp = vi.fn().mockResolvedValue({ data: { user: null, session: null }, error: null })
  const signInWithOAuth = vi.fn().mockResolvedValue({ error: null })
  const createBackendSession = vi.fn<(accessToken: string) => Promise<void>>().mockResolvedValue()
  const signOut = vi
    .fn<(options?: { scope: string }) => Promise<{ error: { message: string } | null }>>()
    .mockResolvedValue({ error: null })
  const destroyBackendSession = vi.fn<() => Promise<void>>().mockResolvedValue()
  const deleteBackendAccount = vi.fn<() => Promise<void>>().mockResolvedValue()
  const resetPasswordForEmail = vi.fn().mockResolvedValue({ error: null })
  const updateUser = vi.fn().mockResolvedValue({ error: null })
  const initialize = vi.fn().mockResolvedValue({ error: null })
  const client = {
    auth: {
      onAuthStateChange,
      signInWithPassword,
      signUp,
      signInWithOAuth,
      signOut,
      resetPasswordForEmail,
      updateUser,
      initialize,
    },
  }

  const auth = createAuthSession({
    mode: 'supabase',
    getSupabaseClient: () => client as unknown as SupabaseClient,
    createBackendSession,
    destroyBackendSession,
    deleteBackendAccount,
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
    signInWithOAuth,
    signOut,
    destroyBackendSession,
    deleteBackendAccount,
    resetPasswordForEmail,
    updateUser,
    initialize,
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

  it('reports an expired session when the backend says that the token has no live session', async () => {
    const h = makeHarness()
    h.createBackendSession.mockRejectedValueOnce(new ApiError('Refused', 401))
    h.auth.start()

    h.emit('INITIAL_SESSION', sessionWith('jwt-one'))

    await vi.waitFor(() =>
      expect(h.auth.store.getState()).toEqual({ kind: 'signedOut', reason: { code: 'expired' } }),
    )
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

  it.each([
    ['a new address', [{ id: 'identity-one' }]],
    ['an address that already has an account', []],
  ])('signUp asks for an email confirmation for %s, with the same answer', async (_label, identities) => {
    const h = makeHarness()
    h.signUp.mockResolvedValue({
      data: { user: { email: 'vedant@example.com', identities }, session: null },
      error: null,
    })

    await expect(h.auth.signUp('vedant@example.com', 'hunter22')).resolves.toEqual({
      confirmEmail: true,
    })
  })

  it('signUp asks for no confirmation when supabase opens a session', async () => {
    const h = makeHarness()
    const session = sessionWith('jwt-one')
    h.signUp.mockResolvedValue({ data: { user: session.user, session }, error: null })

    await expect(h.auth.signUp('vedant@example.com', 'hunter22')).resolves.toEqual({
      confirmEmail: false,
    })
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

  describe('revoke', () => {
    async function signedInHarness() {
      const h = makeHarness()
      h.auth.start()
      h.emit('SIGNED_IN', sessionWith('jwt-one'))
      await vi.waitFor(() => expect(h.auth.store.getState().kind).toBe('signedIn'))
      return h
    }

    it('ends the backend session before touching supabase', async () => {
      const h = await signedInHarness()
      const order: string[] = []
      h.destroyBackendSession.mockImplementation(async () => {
        order.push('DELETE')
      })
      h.signOut.mockImplementation(async () => {
        order.push('supabase')
        return { error: null }
      })

      const result = await h.auth.revoke()

      expect(result).toEqual({ ok: true })
      expect(order).toEqual(['DELETE', 'supabase'])
      expect(h.auth.store.getState()).toEqual({ kind: 'signedOut', reason: { code: 'noSession' } })
    })

    it('stays signedIn and reports the message when the DELETE fails', async () => {
      const h = await signedInHarness()
      h.destroyBackendSession.mockRejectedValue(new Error('Could not sign out.'))

      const result = await h.auth.revoke()

      expect(result).toEqual({ ok: false, message: 'Could not sign out.' })
      expect(h.auth.store.getState()).toEqual({ kind: 'signedIn', email: 'vedant@example.com' })
      expect(h.signOut).not.toHaveBeenCalled()
    })

    it('falls back to a local supabase sign-out when the global one errors', async () => {
      const h = await signedInHarness()
      h.signOut.mockResolvedValueOnce({ error: { message: 'network down' } })

      const result = await h.auth.revoke()

      expect(result).toEqual({ ok: true })
      expect(h.signOut).toHaveBeenLastCalledWith({ scope: 'local' })
      expect(h.auth.store.getState().kind).toBe('signedOut')
    })

    it('falls back to a local supabase sign-out when the global one throws', async () => {
      const h = await signedInHarness()
      h.signOut.mockRejectedValueOnce(new Error('network down'))

      const result = await h.auth.revoke()

      expect(result).toEqual({ ok: true })
      expect(h.signOut).toHaveBeenLastCalledWith({ scope: 'local' })
    })

    it('does nothing in disabled mode', async () => {
      const h = makeHarness({ mode: 'disabled' })

      const result = await h.auth.revoke()

      expect(result).toEqual({ ok: true })
      expect(h.destroyBackendSession).not.toHaveBeenCalled()
      expect(h.signOut).not.toHaveBeenCalled()
      expect(h.auth.store.getState()).toEqual({ kind: 'disabled' })
    })

    it('is harmless to run a second time', async () => {
      const h = await signedInHarness()
      await h.auth.revoke()

      const result = await h.auth.revoke()

      expect(result).toEqual({ ok: true })
      expect(h.destroyBackendSession).toHaveBeenCalledTimes(1)
      expect(h.signOut).toHaveBeenCalledTimes(1)
    })

    it('stays signedOut{noSession} when supabase then emits SIGNED_OUT', async () => {
      const h = await signedInHarness()
      await h.auth.revoke()

      h.emit('SIGNED_OUT', null)

      expect(h.auth.store.getState()).toEqual({ kind: 'signedOut', reason: { code: 'noSession' } })
    })

    it('re-exchanges the same token if supabase re-emits it after sign-out', async () => {
      const h = await signedInHarness()
      await h.auth.revoke()

      h.emit('SIGNED_IN', sessionWith('jwt-one'))

      await vi.waitFor(() => expect(h.auth.store.getState().kind).toBe('signedIn'))
      expect(h.createBackendSession).toHaveBeenCalledTimes(2)
    })

    it('lets a token exchange already in flight finish before the DELETE, so no cookie outlives sign-out', async () => {
      const h = await signedInHarness()
      const order: string[] = []
      const refresh = deferred()
      h.createBackendSession.mockImplementation(async () => {
        await refresh.promise
        order.push('POST')
      })
      h.destroyBackendSession.mockImplementation(async () => {
        order.push('DELETE')
      })

      h.emit('TOKEN_REFRESHED', sessionWith('jwt-two'))
      const signingOut = h.auth.revoke()
      await Promise.resolve()
      expect(h.destroyBackendSession).not.toHaveBeenCalled()

      refresh.resolve()
      await signingOut

      expect(order).toEqual(['POST', 'DELETE'])
      expect(h.auth.store.getState()).toEqual({ kind: 'signedOut', reason: { code: 'noSession' } })
    })

    it('ignores auth events that arrive while sign-out is underway', async () => {
      const h = await signedInHarness()
      const deletion = deferred()
      h.destroyBackendSession.mockImplementation(() => deletion.promise)
      h.createBackendSession.mockClear()

      const signingOut = h.auth.revoke()
      h.emit('TOKEN_REFRESHED', sessionWith('jwt-late'))
      deletion.resolve()
      await signingOut

      expect(h.createBackendSession).not.toHaveBeenCalled()
      expect(h.auth.store.getState()).toEqual({ kind: 'signedOut', reason: { code: 'noSession' } })
    })
  })

  describe('signInWithOAuth', () => {
    it('asks supabase to redirect through the provider and back to this origin', async () => {
      const h = makeHarness()

      await h.auth.signInWithOAuth('github')

      expect(h.signInWithOAuth).toHaveBeenCalledWith({
        provider: 'github',
        options: { redirectTo: window.location.origin },
      })
    })

    it('rejects with the message supabase gave', async () => {
      const h = makeHarness()
      h.signInWithOAuth.mockResolvedValue({ error: { message: 'Provider is not enabled' } })

      await expect(h.auth.signInWithOAuth('github')).rejects.toThrow('Provider is not enabled')
    })
  })
})

describe('password recovery', () => {
  const recovering = { kind: 'signedIn', email: 'vedant@example.com', recovery: true }

  it('asks for the link to come back to this origin', async () => {
    const h = makeHarness()
    await h.auth.requestPasswordReset('vedant@example.com')
    expect(h.resetPasswordForEmail).toHaveBeenCalledWith('vedant@example.com', {
      redirectTo: window.location.origin,
    })
  })

  it.each([
    ['before the recovery event', ['INITIAL_SESSION', 'PASSWORD_RECOVERY']],
    ['after the recovery event', ['PASSWORD_RECOVERY', 'INITIAL_SESSION']],
  ])('is reported when the plain session arrives %s', async (_label, events) => {
    const pending = deferred()
    const h = makeHarness()
    h.createBackendSession.mockReturnValueOnce(pending.promise)
    h.auth.start()

    for (const event of events) h.emit(event, sessionWith('jwt-one'))
    pending.resolve()

    await vi.waitFor(() => expect(h.auth.store.getState()).toEqual(recovering))
    expect(h.createBackendSession).toHaveBeenCalledTimes(1)
  })

  it('ends when the new password is saved, and not when saving fails', async () => {
    const h = makeHarness()
    h.auth.start()
    h.emit('PASSWORD_RECOVERY', sessionWith('jwt-one'))
    await vi.waitFor(() => expect(h.auth.store.getState()).toEqual(recovering))

    h.updateUser.mockResolvedValueOnce({ error: { message: 'Too weak' } })
    await expect(h.auth.updatePassword('123456')).rejects.toThrow('Too weak')
    expect(h.auth.store.getState()).toEqual(recovering)

    h.updateUser.mockImplementationOnce(async () => {
      h.emit('USER_UPDATED', sessionWith('jwt-one'))
      return { error: null }
    })
    await h.auth.updatePassword('a better one')
    expect(h.auth.store.getState()).toEqual({ kind: 'signedIn', email: 'vedant@example.com' })
  })

  it('ends when another tab saves the new password', async () => {
    const h = makeHarness()
    h.auth.start()
    h.emit('PASSWORD_RECOVERY', sessionWith('jwt-one'))
    await vi.waitFor(() => expect(h.auth.store.getState()).toEqual(recovering))

    h.emit('USER_UPDATED', sessionWith('jwt-one'))
    await vi.waitFor(() =>
      expect(h.auth.store.getState()).toEqual({ kind: 'signedIn', email: 'vedant@example.com' }),
    )
  })

  it('does not carry over to the next sign-in', async () => {
    const h = makeHarness()
    h.auth.start()
    h.emit('PASSWORD_RECOVERY', sessionWith('jwt-one'))
    await vi.waitFor(() => expect(h.auth.store.getState()).toEqual(recovering))
    await h.auth.revoke()

    h.emit('SIGNED_IN', sessionWith('jwt-two'))
    await vi.waitFor(() =>
      expect(h.auth.store.getState()).toEqual({ kind: 'signedIn', email: 'vedant@example.com' }),
    )
  })

  it('explains an expired link, whichever is reported first', async () => {
    const h = makeHarness()
    h.initialize.mockResolvedValue({
      error: {
        name: 'AuthImplicitGrantRedirectError',
        message: 'Email link is invalid or has expired',
        details: { error: 'access_denied', code: 'otp_expired' },
      },
    })
    h.auth.start()
    await vi.waitFor(() =>
      expect(h.auth.store.getState()).toMatchObject({ reason: { code: 'linkFailed' } }),
    )

    h.emit('INITIAL_SESSION', null)
    expect(h.auth.store.getState()).toMatchObject({
      reason: { code: 'linkFailed', message: expect.stringContaining('expired') },
    })
  })
})

describe('deleteAccount', () => {
  async function signedInHarness() {
    const h = makeHarness()
    h.auth.start()
    h.emit('SIGNED_IN', sessionWith('jwt-one'))
    await vi.waitFor(() => expect(h.auth.store.getState().kind).toBe('signedIn'))
    return h
  }

  it('deletes on the server, then says why the visitor is signed out', async () => {
    const h = await signedInHarness()

    await expect(h.auth.deleteAccount()).resolves.toEqual({ ok: true })
    h.emit('SIGNED_OUT', null)

    expect(h.deleteBackendAccount).toHaveBeenCalledTimes(1)
    expect(h.signOut).toHaveBeenCalled()
    expect(h.auth.store.getState()).toEqual({
      kind: 'signedOut',
      reason: { code: 'accountDeleted' },
    })
  })

  it('keeps the visitor signed in when the server refuses', async () => {
    const h = await signedInHarness()
    h.deleteBackendAccount.mockRejectedValue(new Error('No'))

    await expect(h.auth.deleteAccount()).resolves.toEqual({ ok: false, message: 'No' })
    expect(h.auth.store.getState().kind).toBe('signedIn')
    expect(h.signOut).not.toHaveBeenCalled()
  })

  it('sends the visitor to sign in when the session ended on another device', async () => {
    const h = await signedInHarness()
    h.deleteBackendAccount.mockRejectedValue(new ApiError('No', 401))

    await expect(h.auth.deleteAccount()).resolves.toEqual({ ok: false, message: 'No' })
    expect(h.auth.store.getState()).toEqual({ kind: 'signedOut', reason: { code: 'expired' } })
  })
})
