import { describe, it, expect, vi, beforeEach } from 'vitest'
import { createBackendSession } from './authApi'

describe('createBackendSession', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn())
  })

  it('posts the access token with the cookie jar attached', async () => {
    vi.mocked(fetch).mockResolvedValue(new Response(null, { status: 200 }))

    await createBackendSession('a-supabase-jwt')

    expect(fetch).toHaveBeenCalledWith(
      expect.stringContaining('/auth/session'),
      expect.objectContaining({
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ access_token: 'a-supabase-jwt' }),
      }),
    )
  })

  it('rejects when the backend refuses the token', async () => {
    vi.mocked(fetch).mockResolvedValue(new Response(null, { status: 401 }))

    await expect(createBackendSession('a-bad-jwt')).rejects.toThrow(
      'Could not start a session with the server.',
    )
  })
})
