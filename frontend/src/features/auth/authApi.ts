import { API_BASE_URL, ApiError } from '../../api/client'

/** Exchanges a freshly-verified Supabase access token for the backend's own HttpOnly session
 * cookie (POST /auth/session, see backend/app/routers/auth.py). Everything downstream —
 * including the SSE stream, which cannot carry an Authorization header — rides on that cookie,
 * never on this token again.
 *
 * Deliberately not in api/endpoints.ts: that dispatcher's contract is that its mock and real
 * implementations mean the same thing, and a mock session exchange would be a lie. "There is
 * no backend to hold a session" is the store's 'disabled' state instead.
 */
export async function createBackendSession(accessToken: string): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/auth/session`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ access_token: accessToken }),
  })
  if (!response.ok) {
    throw new ApiError('Could not start a session with the server.', response.status)
  }
}

/** Ends the backend session (DELETE /auth/session). The route is idempotent, so a cookie that
 * already lapsed still answers 204. A network failure is rethrown with the same wording as a
 * refusal because the caller shows the message, and "Failed to fetch" means nothing to a user. */
export function destroyBackendSession(): Promise<void> {
  return sendDelete('/auth/session', 'Could not sign out. Check your connection and try again.')
}

/** Permanently removes the account and everything stored for it (DELETE /account). The response
 * also clears the session cookie. */
export function deleteBackendAccount(): Promise<void> {
  return sendDelete('/account', 'Could not delete your account. Check your connection and try again.')
}

async function sendDelete(path: string, failureMessage: string): Promise<void> {
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method: 'DELETE',
      credentials: 'include',
    })
  } catch {
    throw new Error(failureMessage)
  }
  if (!response.ok) throw new ApiError(failureMessage, response.status)
}
