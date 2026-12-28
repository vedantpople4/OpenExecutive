/**
 * The app's one auth session.
 *
 * Why a module-level store rather than a hook: the useAuth() this replaced opened a fresh
 * onAuthStateChange subscription and fired a fresh POST /auth/session per caller, so a second
 * consumer (a route gate, a sign-out control) meant N subscriptions and N token exchanges per
 * auth event, doubled again by StrictMode. The subscription belongs to the document, not to
 * any component, so it lives outside React.
 */
import { useStore } from 'zustand'
import { createStore, type StoreApi } from 'zustand/vanilla'
import type { Session, SupabaseClient } from '@supabase/supabase-js'
import { ApiError, USE_MOCK_API } from '../../api/client'
import { getSupabaseClient } from '../../api/supabaseClient'
import { createBackendSession, deleteBackendAccount, destroyBackendSession } from './authApi'

export type SignedOutReason =
  | { readonly code: 'noSession' }
  | { readonly code: 'expired' }
  | { readonly code: 'notConfigured'; readonly message: string }
  | { readonly code: 'exchangeFailed'; readonly message: string }
  | { readonly code: 'linkFailed'; readonly message: string }
  | { readonly code: 'accountDeleted' }

export type AuthSession =
  | { readonly kind: 'restoring' }
  | {
      readonly kind: 'signedIn'
      readonly email: string | null
      /** Set when a password reset link opened this session, until a new password is saved. */
      readonly recovery?: true
    }
  | { readonly kind: 'signedOut'; readonly reason: SignedOutReason }
  | { readonly kind: 'disabled' }

export type OAuthProvider = 'github'

export type RevokeResult = { readonly ok: true } | { readonly ok: false; readonly message: string }

export interface AuthSessionDeps {
  /** 'disabled' when there is no backend to hold a session (USE_MOCK_API). */
  readonly mode: 'supabase' | 'disabled'
  readonly getSupabaseClient: () => SupabaseClient
  readonly createBackendSession: (accessToken: string) => Promise<void>
  readonly destroyBackendSession: () => Promise<void>
  readonly deleteBackendAccount: () => Promise<void>
}

export interface AuthSessionHandle {
  /** Read with getState(), watch with subscribe(). Tests drive it with setState(); production
   * transitions all run through the methods below. */
  readonly store: StoreApi<AuthSession>
  start: () => void
  signIn: (email: string, password: string) => Promise<void>
  /** `confirmEmail` is true when no session follows until the visitor opens the link in an email.
   * Supabase gives the same answer for an address that already has a confirmed account. */
  signUp: (email: string, password: string) => Promise<{ readonly confirmEmail: boolean }>
  /** Starts the provider's redirect flow. Resolves just before the browser navigates away; the
   * session arrives on the return trip through the same onAuthStateChange path as a password
   * sign-in. */
  signInWithOAuth: (provider: OAuthProvider) => Promise<void>
  /** Emails a reset link. Resolves the same way for an address with no account. */
  requestPasswordReset: (email: string) => Promise<void>
  updatePassword: (password: string) => Promise<void>
  /** Records that the backend rejected our cookie. */
  expire: () => void
  /** Signs the visitor out. Never rejects: a failure comes back as a message to show. */
  revoke: () => Promise<RevokeResult>
  /** Permanently deletes the account and signs the visitor out. Never rejects, like revoke. */
  deleteAccount: () => Promise<RevokeResult>
}

const EXPIRED_LINK_MESSAGE = 'That link has expired or was already used. Ask for a new one.'

function isExpiredLink(details: unknown): boolean {
  return (details as { code?: string } | null)?.code === 'otp_expired'
}

/** The server refuses a session that ended on another device: a sign-out, a new password or a
 * deleted account. */
function isEndedSession(err: unknown): boolean {
  return err instanceof ApiError && err.status === 401
}

// Resolved at construction, not inside start(), for the reason useAuth's initialAuthState() was
// a lazy useState initializer rather than an effect: a config failure is knowable at boot and
// must not arrive as a write during render. It also leaves start() with subscribing as its only
// job.
function initialSession(deps: AuthSessionDeps): AuthSession {
  if (deps.mode === 'disabled') return { kind: 'disabled' }
  try {
    deps.getSupabaseClient()
  } catch (err) {
    return {
      kind: 'signedOut',
      reason: {
        code: 'notConfigured',
        message: err instanceof Error ? err.message : 'Sign-in is not configured.',
      },
    }
  }
  return { kind: 'restoring' }
}

/** The factory is the test seam: it lets a test run supabase mode under vitest, which forces
 * USE_MOCK_API on. Production has one instance, `authSession` below, and passes no deps. */
export function createAuthSession(deps: AuthSessionDeps): AuthSessionHandle {
  const store = createStore<AuthSession>(() => initialSession(deps))

  /** The token of the most recent SUCCESSFUL exchange, so a failed one is retried by the next
   * event instead of being swallowed by the dedupe. */
  let lastExchangedToken: string | null = null
  /** The token whose POST is in flight, so two events carrying one token share one request. */
  let inFlightToken: string | null = null
  let started = false
  let exchange: Promise<void> = Promise.resolve()
  let revoking = false
  /** Outside the store because the events race: PASSWORD_RECOVERY can arrive while the exchange
   * for the same token is still in flight, and both must end in the same state. */
  let recovering = false

  // The second argument to setState is zustand's `replace`: this state is a discriminated
  // union, and a merge would leave the previous variant's fields behind on the next one.
  function transition(next: AuthSession): void {
    store.setState(next, true)
  }

  function transitionToSignedIn(email: string | null): void {
    transition({ kind: 'signedIn', email, ...(recovering && { recovery: true }) })
  }

  /** One POST /auth/session per distinct access token. TOKEN_REFRESHED carries a new token and
   * so always re-POSTs, which is what extends the 8h backend cookie, and it must not pass
   * through 'restoring' on the way or the gates would flash a splash over a working app. */
  async function adoptSession(session: Session): Promise<void> {
    const token = session.access_token
    const email = session.user.email ?? null
    if (token === lastExchangedToken) {
      transitionToSignedIn(email)
      return
    }
    if (token === inFlightToken) return

    inFlightToken = token
    try {
      await deps.createBackendSession(token)
      lastExchangedToken = token
      transitionToSignedIn(email)
    } catch (err) {
      transition({
        kind: 'signedOut',
        reason: isEndedSession(err)
          ? { code: 'expired' }
          : {
              code: 'exchangeFailed',
              message: err instanceof Error ? err.message : 'Could not start a session.',
            },
      })
    } finally {
      if (inFlightToken === token) inFlightToken = null
    }
  }

  // A refresh token left in local storage would sign the visitor straight back in on the next
  // load, so a failed global sign-out still drops it locally. Neither failure undoes the sign-out
  // the backend already performed.
  async function dropSupabaseSession(): Promise<void> {
    const auth = deps.getSupabaseClient().auth
    try {
      const { error } = await auth.signOut()
      if (!error) return
    } catch {
      // fall through to the local sign-out
    }
    try {
      await auth.signOut({ scope: 'local' })
    } catch {
      // nothing further can be cleared from here
    }
  }

  // Only from 'signedIn', so a burst of 401s from concurrent queries is one transition, and a
  // 401 landing after the session already ended cannot overwrite why it ended.
  function expire(): void {
    if (store.getState().kind !== 'signedIn') return
    lastExchangedToken = null
    transition({ kind: 'signedOut', reason: { code: 'expired' } })
  }

  /** Ends the session once `endBackend` has ended it on the server.
   *
   * The backend cookie goes first: if that request fails the cookie is still live, and painting
   * signed-out over it would show a login form to a visitor whose requests still authenticate.
   * An exchange already in flight is awaited first and new auth events are ignored until the
   * end, because a POST /auth/session that landed after it would mint a fresh cookie. */
  async function endSession(
    endBackend: () => Promise<void>,
    reason: SignedOutReason,
  ): Promise<RevokeResult> {
    if (store.getState().kind !== 'signedIn' || revoking) return { ok: true }
    revoking = true
    try {
      await exchange
      try {
        await endBackend()
      } catch (err) {
        if (isEndedSession(err)) expire()
        return { ok: false, message: err instanceof Error ? err.message : 'Could not sign out.' }
      }
      // Without this reset, supabase re-emitting the same token would hit adoptSession's
      // dedupe and report signedIn with no cookie behind it.
      lastExchangedToken = null
      recovering = false
      transition({ kind: 'signedOut', reason })
      await dropSupabaseSession()
      return { ok: true }
    } finally {
      revoking = false
    }
  }

  return {
    store,

    start() {
      if (started) return
      started = true

      const current = store.getState()
      if (current.kind === 'disabled') return
      if (current.kind === 'signedOut' && current.reason.code === 'notConfigured') return

      // supabase-js fires INITIAL_SESSION immediately on subscribe, so 'restoring' closes on
      // its own with no polling and no timeout. The subscription handle is dropped on purpose:
      // its lifetime is the document's.
      const { auth } = deps.getSupabaseClient()
      auth.onAuthStateChange((event, session) => {
        if (revoking) return
        // Supabase sends these to every open tab, so one that did not save the password must
        // also leave the recovery form.
        if (event === 'PASSWORD_RECOVERY') recovering = true
        if (event === 'USER_UPDATED') recovering = false
        if (!session) {
          lastExchangedToken = null
          recovering = false
          // Supabase reports its own sign-out late, and must not replace why the session ended.
          if (store.getState().kind !== 'signedOut') {
            transition({ kind: 'signedOut', reason: { code: 'noSession' } })
          }
          return
        }
        exchange = adoptSession(session)
      })

      // An expired or used email link comes back as an error in the URL. The client has read it
      // already and only reports it here; the event above just says there is no session.
      void auth.initialize().then(({ error }) => {
        if (error?.name !== 'AuthImplicitGrantRedirectError') return
        if (store.getState().kind === 'signedIn') return
        const expired = 'details' in error && isExpiredLink(error.details)
        transition({
          kind: 'signedOut',
          reason: { code: 'linkFailed', message: expired ? EXPIRED_LINK_MESSAGE : error.message },
        })
      })
    },

    // Success writes no state. The SIGNED_IN event drives the store, so there is one path into
    // 'signedIn' whether the session was just created or restored from a previous visit.
    async signIn(email, password) {
      const { error } = await deps.getSupabaseClient().auth.signInWithPassword({ email, password })
      if (error) throw new Error(error.message)
    },

    async signUp(email, password) {
      const { data, error } = await deps.getSupabaseClient().auth.signUp({ email, password })
      if (error) throw new Error(error.message)
      return { confirmEmail: data.session === null }
    },

    async signInWithOAuth(provider) {
      const { error } = await deps.getSupabaseClient().auth.signInWithOAuth({
        provider,
        options: { redirectTo: window.location.origin },
      })
      if (error) throw new Error(error.message)
    },

    // The bare origin, as for OAuth: it is already on Supabase's redirect allowlist, and an
    // address that is not falls back to Site URL without an error. The PASSWORD_RECOVERY event,
    // not the path, is what opens the new-password form.
    async requestPasswordReset(email) {
      const { error } = await deps
        .getSupabaseClient()
        .auth.resetPasswordForEmail(email, { redirectTo: window.location.origin })
      if (error) throw new Error(error.message)
    },

    async updatePassword(password) {
      const { error } = await deps.getSupabaseClient().auth.updateUser({ password })
      if (error) throw new Error(error.message)
      recovering = false
      const current = store.getState()
      if (current.kind === 'signedIn') transitionToSignedIn(current.email)
    },

    expire,
    revoke: () => endSession(deps.destroyBackendSession, { code: 'noSession' }),
    deleteAccount: () => endSession(deps.deleteBackendAccount, { code: 'accountDeleted' }),
  }
}

/** The one instance. main.tsx starts it outside React, which is what makes the single
 * subscription structural rather than something StrictMode's double-invoked effects could
 * duplicate. */
export const authSession: AuthSessionHandle = createAuthSession({
  mode: USE_MOCK_API ? 'disabled' : 'supabase',
  getSupabaseClient,
  createBackendSession,
  destroyBackendSession,
  deleteBackendAccount,
})

export function useAuthSession(): AuthSession {
  return useStore(authSession.store)
}
