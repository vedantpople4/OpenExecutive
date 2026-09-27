// @vitest-environment jsdom
import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import { createMemoryRouter, RouterProvider, type InitialEntry } from 'react-router-dom'
import { RequireSignedOut } from './authGates'
import { authSession } from '../features/auth/authSession'

function renderGate(initialEntry: InitialEntry = '/login') {
  const router = createMemoryRouter(
    [
      { element: <RequireSignedOut />, children: [{ path: '/login', element: <p>login page</p> }] },
      { path: '/', element: <p>chat page</p> },
      { path: '/dashboard', element: <p>dashboard page</p> },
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

  it('falls back to the app root when nothing recorded where the visitor came from', () => {
    authSession.store.setState({ kind: 'signedIn', email: 'vedant@example.com' }, true)

    renderGate()

    expect(screen.getByText('chat page')).toBeInTheDocument()
  })
})
