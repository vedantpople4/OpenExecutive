import { useEffect, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { useDocumentTitle } from '../../lib/useDocumentTitle'
import { useRunStore } from '../../stores/useRunStore'
import { NewPasswordForm } from './NewPasswordForm'
import { authSession, useAuthSession } from './authSession'
import './AccountPage.css'

export function AccountPage() {
  useDocumentTitle('Your account')
  const session = useAuthSession()
  const [saved, setSaved] = useState(false)

  return (
    <div className="account-page">
      <h1>Your account</h1>
      {session.kind === 'signedIn' ? (
        <>
          {session.email && <p>You are signed in as {session.email}.</p>}
          <section aria-labelledby="password-heading">
            <h2 id="password-heading">Password</h2>
            <p>If you sign in with GitHub, you can add a password to sign in with your email too.</p>
            <NewPasswordForm submitLabel="Save password" onSaved={() => setSaved(true)} />
            <p role="status">{saved && 'Your new password is saved.'}</p>
          </section>
          <DeleteAccount />
        </>
      ) : (
        <p>There is no account while the app is running on sample data.</p>
      )}
    </div>
  )
}

function DeleteAccount() {
  const queryClient = useQueryClient()
  const resetActiveRun = useRunStore((s) => s.resetActiveRun)
  const [confirming, setConfirming] = useState(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const keepRef = useRef<HTMLButtonElement>(null)
  const openRef = useRef<HTMLButtonElement>(null)
  const wasConfirming = useRef(false)

  // As in HistoryItem: the pressed button unmounts, and the safe choice gets the focus.
  useEffect(() => {
    if (confirming) keepRef.current?.focus()
    else if (wasConfirming.current) openRef.current?.focus()
    wasConfirming.current = confirming
  }, [confirming])

  // No navigation on success: the route gate sends a signedOut visitor to /login on its own.
  async function handleDelete() {
    setPending(true)
    setError(null)
    const result = await authSession.deleteAccount()
    if (result.ok) {
      queryClient.clear()
      resetActiveRun()
      return
    }
    setError(result.message)
    setPending(false)
  }

  return (
    <section aria-labelledby="delete-heading">
      <h2 id="delete-heading">Delete your account</h2>
      <p id="delete-consequence">
        This permanently deletes your account and all your decisions, and stops any deliberation in
        progress. You cannot undo it.
      </p>
      {confirming ? (
        <div className="account-page__confirm" role="group" aria-label="Confirm account deletion">
          <button
            type="button"
            ref={keepRef}
            className="button"
            onClick={() => {
              setConfirming(false)
              setError(null)
            }}
            disabled={pending}
          >
            Keep my account
          </button>
          <button
            type="button"
            className="button account-page__delete"
            aria-describedby="delete-consequence"
            onClick={() => void handleDelete()}
            disabled={pending}
          >
            {pending ? 'Deleting…' : 'Delete everything permanently'}
          </button>
        </div>
      ) : (
        <button type="button" ref={openRef} className="button" onClick={() => setConfirming(true)}>
          Delete my account…
        </button>
      )}
      {error && (
        <p className="auth-form__error" role="alert">
          {error}
        </p>
      )}
    </section>
  )
}
