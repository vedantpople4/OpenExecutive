import { useState, type FormEvent } from 'react'
import { authSession, useAuthSession, type AuthSession, type OAuthProvider } from './authSession'
import './AuthForm.css'
import './LoginPage.css'

function blockedMessage(session: AuthSession): string | null {
  if (session.kind === 'disabled') {
    return 'Sign-in is disabled while the app is running on mock data.'
  }
  if (session.kind === 'signedOut' && session.reason.code === 'notConfigured') {
    return session.reason.message
  }
  return null
}

function endedMessage(session: AuthSession): string | null {
  if (session.kind !== 'signedOut') return null
  switch (session.reason.code) {
    case 'expired':
      return 'Your session expired. Sign in again.'
    case 'accountDeleted':
      return 'Your account and all its data are deleted.'
    case 'linkFailed':
    case 'exchangeFailed':
      return session.reason.message
    default:
      return null
  }
}

const SUBMIT_LABEL = { signIn: 'Sign in', signUp: 'Create account', reset: 'Email me a reset link' }

export function LoginPage() {
  const session = useAuthSession()
  const [mode, setMode] = useState<'signIn' | 'signUp' | 'reset'>('signIn')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [resetSentTo, setResetSentTo] = useState<string | null>(null)
  const [confirmSentTo, setConfirmSentTo] = useState<string | null>(null)

  function switchTo(next: typeof mode) {
    setMode(next)
    setFormError(null)
    setResetSentTo(null)
    setConfirmSentTo(null)
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setSubmitting(true)
    setFormError(null)
    setResetSentTo(null)
    setConfirmSentTo(null)
    try {
      if (mode === 'reset') {
        await authSession.requestPasswordReset(email)
        setResetSentTo(email)
      } else if (mode === 'signIn') {
        await authSession.signIn(email, password)
      } else {
        const { confirmEmail } = await authSession.signUp(email, password)
        if (confirmEmail) setConfirmSentTo(email)
      }
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Something went wrong.')
    } finally {
      setSubmitting(false)
    }
  }

  async function handleOAuth(provider: OAuthProvider) {
    setSubmitting(true)
    setFormError(null)
    try {
      await authSession.signInWithOAuth(provider)
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Something went wrong.')
      setSubmitting(false)
    }
  }

  const notice = blockedMessage(session)
  const ended = endedMessage(session)

  return (
    <main className="login-page">
      <form className="login-form auth-form" onSubmit={handleSubmit}>
        <h1>OpenExec</h1>
        <div className="login-form__providers">
          <button
            type="button"
            className="login-form__provider"
            disabled={submitting || notice !== null}
            onClick={() => void handleOAuth('github')}
          >
            Continue with GitHub
          </button>
        </div>
        <p className="login-form__divider">or</p>
        <label>
          Email
          <input
            type="email"
            required
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </label>
        {mode !== 'reset' && (
          <label>
            Password
            <input
              type="password"
              required
              minLength={6}
              autoComplete={mode === 'signIn' ? 'current-password' : 'new-password'}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
        )}
        {mode === 'signIn' && (
          <button type="button" className="login-form__switch" onClick={() => switchTo('reset')}>
            Forgot your password?
          </button>
        )}
        {notice && <p className="login-form__notice">{notice}</p>}
        {ended && (
          <p className="login-form__notice" role="status">
            {ended}
          </p>
        )}
        {resetSentTo && (
          <p className="login-form__notice" role="status">
            If {resetSentTo} has an account, a reset link is on its way. Check your spam folder too.
          </p>
        )}
        {confirmSentTo && (
          <p className="login-form__notice" role="status">
            Check your email to finish signing up. If {confirmSentTo} is new here, a confirmation link
            is on its way. Check your spam folder too. If you already have an account, sign in instead.
          </p>
        )}
        {formError && (
          <p className="auth-form__error" role="alert">
            {formError}
          </p>
        )}
        <button type="submit" disabled={submitting || notice !== null}>
          {submitting ? 'Please wait…' : SUBMIT_LABEL[mode]}
        </button>
        <button
          type="button"
          className="login-form__switch"
          onClick={() => switchTo(mode === 'signIn' ? 'signUp' : 'signIn')}
        >
          {mode === 'signIn' && "Don't have an account? Sign up"}
          {mode === 'signUp' && 'Already have an account? Sign in'}
          {mode === 'reset' && 'Back to sign in'}
        </button>
      </form>
    </main>
  )
}
