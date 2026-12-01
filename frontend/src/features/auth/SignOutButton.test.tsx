// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from 'vitest'
import { screen, fireEvent, waitFor } from '@testing-library/react'
import { renderWithProviders } from '../../test/renderWithProviders'
import { Sidebar } from '../sidebar/Sidebar'
import { authSession, type AuthSession, type RevokeResult } from './authSession'

const signedIn: AuthSession = { kind: 'signedIn', email: 'vedant@example.com' }

function setSession(next: AuthSession) {
  authSession.store.setState(next, true)
}

function deferredRevoke() {
  let resolve!: (result: RevokeResult) => void
  const promise = new Promise<RevokeResult>((res) => {
    resolve = res
  })
  return { promise, resolve }
}

// Mounted inside the real Sidebar because that is where the app renders it, and because the
// expanded footer unmounts on collapse: a button wired into only one branch must fail here.
describe('SignOutButton', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    setSession({ kind: 'disabled' })
  })

  it.each<[string, AuthSession]>([
    ['signedOut', { kind: 'signedOut', reason: { code: 'noSession' } }],
    ['restoring', { kind: 'restoring' }],
    ['disabled', { kind: 'disabled' }],
  ])('renders nothing when %s', (_label, session) => {
    setSession(session)

    renderWithProviders(<Sidebar />)

    expect(screen.queryByRole('button', { name: 'Sign out' })).not.toBeInTheDocument()
  })

  it('shows the email and the button when signed in', () => {
    setSession(signedIn)

    renderWithProviders(<Sidebar />)

    expect(screen.getByText('vedant@example.com')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Sign out' })).toBeInTheDocument()
  })

  it('shows the icon button when the sidebar is collapsed', () => {
    setSession(signedIn)

    renderWithProviders(<Sidebar collapsed />)

    expect(screen.getByRole('button', { name: 'Sign out' })).toBeInTheDocument()
    expect(screen.queryByText('vedant@example.com')).not.toBeInTheDocument()
  })

  it.each([
    ['expanded', false],
    ['collapsed', true],
  ])('disables the %s button while the sign-out is in flight', async (_label, collapsed) => {
    setSession(signedIn)
    const pending = deferredRevoke()
    const revoke = vi.spyOn(authSession, 'revoke').mockReturnValue(pending.promise)
    renderWithProviders(<Sidebar collapsed={collapsed} />)

    fireEvent.click(screen.getByRole('button', { name: 'Sign out' }))

    expect(revoke).toHaveBeenCalledTimes(1)
    expect(screen.getByRole('button', { name: 'Sign out' })).toBeDisabled()
    pending.resolve({ ok: false, message: 'Could not sign out.' })
    await waitFor(() => expect(screen.getByRole('button', { name: 'Sign out' })).toBeEnabled())
  })

  it('shows the failure and leaves the visitor signed in', async () => {
    setSession(signedIn)
    vi.spyOn(authSession, 'revoke').mockResolvedValue({
      ok: false,
      message: 'Could not sign out. Check your connection and try again.',
    })
    const { queryClient } = renderWithProviders(<Sidebar />)
    const clear = vi.spyOn(queryClient, 'clear')

    fireEvent.click(screen.getByRole('button', { name: 'Sign out' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Could not sign out. Check your connection and try again.',
    )
    expect(authSession.store.getState()).toEqual(signedIn)
    expect(clear).not.toHaveBeenCalled()
  })

  it('carries the failure on the collapsed icon, where no sentence fits', async () => {
    setSession(signedIn)
    vi.spyOn(authSession, 'revoke').mockResolvedValue({ ok: false, message: 'Could not sign out.' })
    renderWithProviders(<Sidebar collapsed />)

    fireEvent.click(screen.getByRole('button', { name: 'Sign out' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Could not sign out.')
    expect(screen.getByRole('button', { name: 'Sign out' })).toHaveAttribute(
      'title',
      'Could not sign out.',
    )
  })

  it('clears the query cache once signed out', async () => {
    setSession(signedIn)
    vi.spyOn(authSession, 'revoke').mockImplementation(async () => {
      setSession({ kind: 'signedOut', reason: { code: 'noSession' } })
      return { ok: true }
    })
    const { queryClient } = renderWithProviders(<Sidebar />)
    queryClient.setQueryData(['decisions'], ['a previous visitor\'s decision'])

    fireEvent.click(screen.getByRole('button', { name: 'Sign out' }))

    await waitFor(() => expect(queryClient.getQueryData(['decisions'])).toBeUndefined())
  })
})
