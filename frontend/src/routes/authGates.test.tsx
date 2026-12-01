// @vitest-environment jsdom
import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { createMemoryRouter, RouterProvider, useLocation, type InitialEntry } from 'react-router-dom'
import { RequireSignedIn, RequireSignedOut } from './authGates'
import { authSession, type AuthSession } from '../features/auth/authSession'

function ChatAt() {
  const { pathname, search, hash } = useLocation()
  return <p>chat at {pathname + search + hash}</p>
}

function renderGate(initialEntry: InitialEntry = '/login') {
  const router = createMemoryRouter(
    [
      { element: <RequireSignedOut />, children: [{ path: '/login', element: <p>login page</p> }] },
      { path: '/', element: <p>chat page</p> },
      { path: '/dashboard', element: <p>dashboard page</p> },
      { path: '/chat/:runId', element: <ChatAt /> },
    ],
    { initialEntries: [initialEntry] },
  )
  return render(<RouterProvider router={router} />)
}

describe('RequireSignedOut', () => {
  it('renders the outlet for a signed-out visitor', () => {
    authSession.store.setState({ kind: 'signedOut', reason: { code: 'noSession' } }, true)

    renderGate()

    expect(screen.getByText('login page')).toBeInTheDocument()
  })

  it('renders the outlet in mock mode', () => {
    authSession.store.setState({ kind: 'disabled' }, true)

    renderGate()

    expect(screen.getByText('login page')).toBeInTheDocument()
  })

  it('shows a loading placeholder while restoring, never the form', () => {
    authSession.store.setState({ kind: 'restoring' }, true)

    renderGate()

    expect(screen.queryByText('login page')).not.toBeInTheDocument()
    expect(document.querySelector('.route-loading')).not.toBeNull()
  })

  it('bounces an already signed-in visitor to where they came from', () => {
    authSession.store.setState({ kind: 'signedIn', email: 'vedant@example.com' }, true)

    renderGate({ pathname: '/login', state: { from: { pathname: '/dashboard' } } })

    expect(screen.getByText('dashboard page')).toBeInTheDocument()
    expect(screen.queryByText('login page')).not.toBeInTheDocument()
  })

  it('keeps the query string and hash of where the visitor came from', () => {
    authSession.store.setState({ kind: 'signedIn', email: 'vedant@example.com' }, true)

    renderGate({
      pathname: '/login',
      state: { from: { pathname: '/chat/abc123', search: '?tab=summary', hash: '#risks' } },
    })

    expect(screen.getByText('chat at /chat/abc123?tab=summary#risks')).toBeInTheDocument()
  })

  it('falls back to the app root when nothing recorded where the visitor came from', () => {
    authSession.store.setState({ kind: 'signedIn', email: 'vedant@example.com' }, true)

    renderGate()

    expect(screen.getByText('chat page')).toBeInTheDocument()
  })
})

describe('RequireSignedIn', () => {
  function renderProtected(session: AuthSession) {
    authSession.store.setState(session, true)
    const ProtectedPage = vi.fn(() => <p>protected page</p>)
    const router = createMemoryRouter(
      [
        { path: '/login', element: <p>login page</p> },
        {
          element: <RequireSignedIn />,
          children: [{ path: '/chat/:runId', element: <ProtectedPage /> }],
        },
      ],
      { initialEntries: ['/chat/abc123'] },
    )
    render(<RouterProvider router={router} />)
    return { router, ProtectedPage }
  }

  it('renders the outlet for a signed-in visitor', () => {
    renderProtected({ kind: 'signedIn', email: 'vedant@example.com' })

    expect(screen.getByText('protected page')).toBeInTheDocument()
  })

  it('renders the outlet in mock mode', () => {
    renderProtected({ kind: 'disabled' })

    expect(screen.getByText('protected page')).toBeInTheDocument()
  })

  it('sends a signed-out visitor to /login, remembering where they were headed', () => {
    const { router, ProtectedPage } = renderProtected({
      kind: 'signedOut',
      reason: { code: 'noSession' },
    })

    expect(screen.getByText('login page')).toBeInTheDocument()
    expect(router.state.location.state).toMatchObject({ from: { pathname: '/chat/abc123' } })
    expect(ProtectedPage).not.toHaveBeenCalled()
  })

  it('waits while restoring, neither redirecting nor rendering the protected page', () => {
    const { router, ProtectedPage } = renderProtected({ kind: 'restoring' })

    expect(document.querySelector('.route-loading')).not.toBeNull()
    expect(router.state.location.pathname).toBe('/chat/abc123')
    expect(ProtectedPage).not.toHaveBeenCalled()
  })
})
