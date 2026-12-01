// @vitest-environment jsdom
import { act } from 'react'
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import { useQuery } from '@tanstack/react-query'
import { Outlet, useParams } from 'react-router-dom'
import { App } from './App'
import { ApiError } from './api/client'
import { authSession } from './features/auth/authSession'
import { queryClient } from './queryClient'
import { router } from './routes/router'

const probe = vi.hoisted(() => ({ shellRenders: 0, pageRenders: 0, status: 200 }))

const LOOP_OBSERVATION_WINDOW_MS = 100
const MAX_PAGE_RENDERS_WITHOUT_A_LOOP = 2

vi.mock('./routes/AppShell', () => ({
  AppShell: () => {
    probe.shellRenders++
    return <Outlet />
  },
}))

vi.mock('./features/chat/ChatPage', () => ({
  ChatPage: function ProbeChatPage() {
    probe.pageRenders++
    const { runId } = useParams()
    useQuery({
      queryKey: ['probe', runId],
      queryFn: () =>
        probe.status === 200
          ? Promise.resolve('ok')
          : Promise.reject(new ApiError('Not authenticated', probe.status)),
    })
    return <p>chat {runId}</p>
  },
}))

describe('auth routing through the real router', () => {
  beforeEach(async () => {
    probe.shellRenders = 0
    probe.pageRenders = 0
    probe.status = 200
    await router.navigate('/chat/abc123')
  })

  afterEach(() => {
    queryClient.clear()
  })

  it('bounces a signed-out visitor to /login and returns them once signed in', async () => {
    authSession.store.setState({ kind: 'signedOut', reason: { code: 'noSession' } }, true)

    render(<App />)

    expect(await screen.findByLabelText('Email')).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/login')
    expect(probe.shellRenders).toBe(0)
    expect(probe.pageRenders).toBe(0)

    act(() => {
      authSession.store.setState({ kind: 'signedIn', email: 'vedant@example.com' }, true)
    })

    expect(await screen.findByText('chat abc123')).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/chat/abc123')
  })

  it('a 401 on a protected page ends on /login with the session expired, without looping', async () => {
    authSession.store.setState({ kind: 'signedIn', email: 'vedant@example.com' }, true)
    probe.status = 401

    render(<App />)

    expect(await screen.findByText('Your session expired. Sign in again.')).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/login')
    expect(authSession.store.getState()).toEqual({ kind: 'signedOut', reason: { code: 'expired' } })

    await new Promise((resolve) => setTimeout(resolve, LOOP_OBSERVATION_WINDOW_MS))
    expect(router.state.location.pathname).toBe('/login')
    expect(probe.pageRenders).toBeLessThanOrEqual(MAX_PAGE_RENDERS_WITHOUT_A_LOOP)
  })
})
