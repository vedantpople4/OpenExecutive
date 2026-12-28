import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import { authSession, useAuthSession } from './authSession'
import './SignOutButton.css'

/** A door with an arrow leaving through it. */
function SignOutIcon() {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M9 2.5H3.5v11H9" />
      <path d="M7 8h7" />
      <path d="M11.5 5.5L14 8l-2.5 2.5" />
    </svg>
  )
}

function AccountIcon() {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      aria-hidden="true"
    >
      <circle cx="8" cy="5.5" r="2.75" />
      <path d="M2.75 14c.6-2.6 2.6-4 5.25-4s4.65 1.4 5.25 4" />
    </svg>
  )
}

// No navigation on success: the route gate sends a signedOut visitor to /login on its own.
export function SignOutButton({ collapsed }: { collapsed: boolean }) {
  const session = useAuthSession()
  const queryClient = useQueryClient()
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  if (session.kind !== 'signedIn') return null
  const { email } = session

  async function handleSignOut() {
    setPending(true)
    setError(null)
    const result = await authSession.revoke()
    if (result.ok) {
      // The next visitor to sign in on this tab must not see the previous one's decisions.
      queryClient.clear()
      return
    }
    setError(result.message)
    setPending(false)
  }

  return (
    <div className={`sign-out${collapsed ? ' sign-out--collapsed' : ''}`}>
      {collapsed ? (
        <>
          <Link to="/account" className="sign-out__icon" aria-label="Your account" title="Your account">
            <AccountIcon />
          </Link>
          <button
            type="button"
            className={`sign-out__icon${error ? ' sign-out__icon--failed' : ''}`}
            onClick={handleSignOut}
            disabled={pending}
            aria-label="Sign out"
            title={error ?? 'Sign out'}
          >
            <SignOutIcon />
          </button>
        </>
      ) : (
        <div className="sign-out__row">
          <Link
            to="/account"
            className="sign-out__email"
            aria-label={email ? `Your account, ${email}` : undefined}
            title={email ?? undefined}
          >
            {email ?? 'Your account'}
          </Link>
          <button
            type="button"
            className="sign-out__button"
            onClick={handleSignOut}
            disabled={pending}
          >
            Sign out
          </button>
        </div>
      )}
      {/* The collapsed rail is 2.25rem wide and cannot hold a sentence, so there the message is
          announced, carried by the icon's tooltip, and signalled by the icon turning red. */}
      {error && (
        <p className={`sign-out__error${collapsed ? ' sr-only' : ''}`} role="alert">
          {error}
        </p>
      )}
    </div>
  )
}
