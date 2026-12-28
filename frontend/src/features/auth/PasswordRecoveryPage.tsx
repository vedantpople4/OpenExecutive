import { useState } from 'react'
import { useDocumentTitle } from '../../lib/useDocumentTitle'
import { NewPasswordForm } from './NewPasswordForm'
import { authSession } from './authSession'
import './LoginPage.css'

/** Shown in place of the app when a reset link opened the session. Saving ends the recovery, and
 * the route gate then shows the page the visitor was on their way to. */
export function PasswordRecoveryPage({ email }: { email: string | null }) {
  useDocumentTitle('Choose a new password')
  const [error, setError] = useState<string | null>(null)

  async function handleSignOut() {
    const result = await authSession.revoke()
    if (!result.ok) setError(result.message)
  }

  return (
    <main className="login-page">
      <div className="login-form">
        <h1>Choose a new password</h1>
        {email && <p className="login-form__notice">For {email}</p>}
        <NewPasswordForm submitLabel="Save and continue" />
        {error && (
          <p className="auth-form__error" role="alert">
            {error}
          </p>
        )}
        <button type="button" className="login-form__switch" onClick={() => void handleSignOut()}>
          Sign out without changing it
        </button>
      </div>
    </main>
  )
}
