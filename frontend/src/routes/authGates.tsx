import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { useAuthSession } from '../features/auth/authSession'

interface FromLocationState {
  readonly from?: { readonly pathname?: string }
}

/** Wraps /login. Bounces an already-signed-in visitor back to where they came from, so a hard
 * refresh at /login while signed in never flashes the form. `RequireSignedIn` (phase 2) is the
 * other half of this gate pair and is deliberately not here yet -- it must land together with
 * queryClient.ts's 401 handler swap, or the two gates fight over who owns navigating from a
 * stale session. */
export function RequireSignedOut() {
  const session = useAuthSession()
  const location = useLocation()

  if (session.kind === 'restoring') {
    return <p className="route-loading">Loading...</p>
  }

  if (session.kind === 'signedIn') {
    const state = location.state as FromLocationState | null
    return <Navigate to={state?.from?.pathname ?? '/'} replace />
  }

  return <Outlet />
}
