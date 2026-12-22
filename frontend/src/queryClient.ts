import { MutationCache, QueryCache, QueryClient } from '@tanstack/react-query'
import { ApiError } from './api/client'
import { authSession } from './features/auth/authSession'

function isSessionRejected(error: unknown): boolean {
  return error instanceof ApiError && error.status === 401
}

function isOriginRejected(error: unknown): boolean {
  return error instanceof ApiError && error.status === 403
}

export function isAuthError(error: unknown): boolean {
  return isSessionRejected(error) || isOriginRejected(error)
}

// Never navigate from here. While the store still says signedIn, a jump to /login is bounced
// straight back by RequireSignedOut and the query refires: an infinite loop. Expiring the
// session lets RequireSignedIn do the one redirect. Exported for the requests ChatPage and the
// deliberation stream make outside React Query, which the caches below never see.
export function expireRejectedSession(error: unknown) {
  if (isSessionRejected(error)) authSession.expire()
}

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      refetchOnWindowFocus: false,
      // No point burning the default 3 retries against a 401/403 -- it won't resolve itself.
      retry: (failureCount, error) => !isAuthError(error) && failureCount < 3,
    },
  },
  queryCache: new QueryCache({ onError: expireRejectedSession }),
  mutationCache: new MutationCache({ onError: expireRejectedSession }),
})
