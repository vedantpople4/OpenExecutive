import { useState, type FormEvent } from 'react'
import { authSession, useAuthSession, type AuthSession, type OAuthProvider } from './authSession'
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

export function LoginPage() {
  const session = useAuthSession()
  const [mode, setMode] = useState<'signIn' | 'signUp'>('signIn')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setSubmitting(true)
    setFormError(null)
    try {
      if (mode === 'signIn') {
        await authSession.signIn(email, password)
      } else {
        await authSession.signUp(email, password)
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
  const expired = session.kind === 'signedOut' && session.reason.code === 'expired'

  return (
    <div className="login-page">
      <form className="login-form" onSubmit={handleSubmit}>
        <h1>OpenExec</h1>
        <div className="login-form__providers">
          <button
            type="button"
            className="login-form__provider"
            disabled={submitting || notice !== null}
            onClick={() => void handleOAuth('google')}
          >
            Continue with Google
          </button>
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
        {notice && <p className="login-form__notice">{notice}</p>}
        {expired && <p className="login-form__notice">Your session expired. Sign in again.</p>}
        {formError && (
          <p className="login-form__error" role="alert">
            {formError}
          </p>
        )}
        <button type="submit" disabled={submitting || notice !== null}>
          {submitting ? 'Please wait…' : mode === 'signIn' ? 'Sign in' : 'Create account'}
        </button>
        <button
          type="button"
          className="login-form__switch"
          onClick={() => setMode(mode === 'signIn' ? 'signUp' : 'signIn')}
        >
          {mode === 'signIn' ? "Don't have an account? Sign up" : 'Already have an account? Sign in'}
        </button>
      </form>
    </div>
  )
}
