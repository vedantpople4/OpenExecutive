import { describe, it, expect, vi, beforeEach } from 'vitest'
import { createBackendSession, destroyBackendSession } from './authApi'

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

    await expect(createBackendSession('a-bad-jwt')).rejects.toMatchObject({
      message: 'Could not start a session with the server.',
      status: 401,
    })
  })
})

describe('destroyBackendSession', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn())
  })

  it('sends DELETE with the cookie jar attached', async () => {
    vi.mocked(fetch).mockResolvedValue(new Response(null, { status: 204 }))

    await destroyBackendSession()

    expect(fetch).toHaveBeenCalledWith(
      expect.stringMatching(/\/auth\/session$/),
      expect.objectContaining({ method: 'DELETE', credentials: 'include' }),
    )
  })

  it('rejects when the backend fails', async () => {
    vi.mocked(fetch).mockResolvedValue(new Response(null, { status: 500 }))

    await expect(destroyBackendSession()).rejects.toThrow('Could not sign out.')
  })

  it('rejects with the same readable message when the network fails', async () => {
    vi.mocked(fetch).mockRejectedValue(new TypeError('Failed to fetch'))

    await expect(destroyBackendSession()).rejects.toThrow('Could not sign out.')
  })
})
