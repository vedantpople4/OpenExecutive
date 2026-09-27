import { useEffect, useState, type FormEvent } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { authSession, useAuthSession, type AuthSession } from './authSession'
import './LoginPage.css'

interface FromLocationState {
  readonly from?: { readonly pathname?: string }
}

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
  const navigate = useNavigate()
  const location = useLocation()
  const [mode, setMode] = useState<'signIn' | 'signUp'>('signIn')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  // signIn() resolving is Supabase accepting credentials, not the backend cookie existing yet;
  // that exchange is a separate async hop the store reports through `session.kind`, so this
  // effect -- not the submit handler -- is what may navigate.
  useEffect(() => {
    if (session.kind !== 'signedIn') return
    const state = location.state as FromLocationState | null
    navigate(state?.from?.pathname ?? '/', { replace: true })
  }, [session.kind, location.state, navigate])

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

  const notice = blockedMessage(session)

  return (
    <div className="login-page">
      <form className="login-form" onSubmit={handleSubmit}>
        <h1>OpenExec</h1>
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
