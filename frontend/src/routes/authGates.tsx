import { Navigate, Outlet, useLocation, type Path } from 'react-router-dom'
import { useAuthSession } from '../features/auth/authSession'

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
    return <Navigate to="/login" replace state={{ from: location }} />
  }

  return <Outlet />
}
