import { Navigate, Outlet, useLocation, type Path } from 'react-router-dom'
import { useAuthSession } from '../features/auth/authSession'
import { PasswordRecoveryPage } from '../features/auth/PasswordRecoveryPage'

interface FromLocationState {
  readonly from?: Partial<Path>
}

export function RequireSignedOut() {
  const session = useAuthSession()
  const location = useLocation()

  if (session.kind === 'restoring') {
    return <p className="route-loading">Loading...</p>
  }

  if (session.kind === 'signedIn') {
    const state = location.state as FromLocationState | null
    return <Navigate to={state?.from ?? '/'} replace />
  }

  return <Outlet />
}

export function RequireSignedIn() {
  const session = useAuthSession()
  const location = useLocation()

  if (session.kind === 'restoring') {
    return <p className="route-loading">Loading...</p>
  }

  if (session.kind === 'signedOut') {
    // Supabase puts the reason a link failed in the hash. The store holds it already, and coming
    // back to it after sign-in would only leave it in the address bar.
    const from = location.hash.includes('error=') ? { ...location, hash: '' } : location
    return <Navigate to="/login" replace state={{ from }} />
  }

  if (session.kind === 'signedIn' && session.recovery) {
    return <PasswordRecoveryPage email={session.email} />
  }

  return <Outlet />
}
